"""Pluggable AI providers: Antigravity CLI (agy), OpenAI-compatible API, and local Ollama."""
import base64
import json
import os
import re
import shutil
import subprocess
import time
from pathlib import Path
from urllib.error import HTTPError, URLError
from urllib.request import ProxyHandler, Request, build_opener, urlopen

_REAL_SUBPROCESS_RUN = subprocess.run

PROVIDERS = [
    ("agy", "Antigravity CLI (agy · Gemini)"),
    ("openai", "OpenAI 兼容 API（DeepSeek / Gemini API / 智谱 / 硅基流动等）"),
    ("ollama", "本地 Ollama 模型（完全离线）"),
]


def agy_exe() -> str:
    exe = shutil.which("agy.exe") or shutil.which("agy.cmd") or shutil.which("agy")
    if not exe:
        fallback = Path(os.environ.get("LOCALAPPDATA", "")) / "agy" / "bin" / "agy.exe"
        if fallback.is_file():
            exe = str(fallback)
    if not exe:
        raise RuntimeError("未找到 Antigravity CLI (agy)，请确认已安装并登录 Antigravity。")
    return exe


def _extract_json_dict(raw_text: str, schema_obj: dict | None = None) -> dict | None:
    raw = (raw_text or "").strip()
    if not raw:
        return None
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*|\s*```$", "", raw, flags=re.S)
    candidates = [raw]
    m = re.search(r"\{[\s\S]*\}", raw)
    if m and m.group(0) != raw:
        candidates.append(m.group(0))
    req = set((schema_obj or {}).get("required", []))
    for cand in candidates:
        try:
            parsed = json.loads(cand)
        except Exception:
            continue
        if isinstance(parsed, dict) and (not req or req <= set(parsed)):
            return parsed
    return None


def _try_extract_agy_json(payload, schema_obj: dict, strict_req: bool = False) -> dict | None:
    if not isinstance(payload, dict):
        return None
    data = payload.get("structured_output")
    if isinstance(data, dict):
        if not strict_req:
            return data
        req = set(schema_obj.get("required", []))
        if not req or req <= set(data):
            return data
    return _extract_json_dict(payload.get("response") or "", schema_obj if strict_req else None)


def check_account(cfg: dict, agy_resolver=None, run_fn=None, verify_remote: bool = False) -> str:
    """Verify the active AI provider is configured and reachable."""
    provider = (cfg.get("ai_provider") or "agy").lower()
    if provider == "agy":
        exe = agy_resolver() if agy_resolver else agy_exe()
        runner = run_fn or subprocess.run
        r = runner([exe, "usage"], capture_output=True, timeout=30, stdin=subprocess.DEVNULL)
        out = (r.stdout + r.stderr).decode("utf-8", "replace").lower()
        if r.returncode or ("limit" not in out and "gemini" not in out):
            raise RuntimeError("未确认 Antigravity (agy) 登录状态，请先在终端运行 agy 登录。")
        return "Antigravity CLI (agy) 已就绪"

    if provider == "openai":
        base = (cfg.get("api_base") or "").strip().rstrip("/")
        key = (cfg.get("api_key") or "").strip()
        model = (cfg.get("ai_model") or "").strip()
        if not base or not key or not model:
            raise RuntimeError("请先在「设置」中填好 OpenAI 兼容 API 的 Base URL、API Key 与模型名称。")
        if not verify_remote:
            return f"OpenAI 兼容接口已配置（{model}）"
        headers = {"Authorization": f"Bearer {key}", "User-Agent": "StudyInbox-Workbench/1.0"}
        models_url = base[:-len("/chat/completions")] + "/models" if base.endswith("/chat/completions") else (base + "/models")
        try:
            req = Request(models_url, headers=headers)
            with urlopen(req, timeout=12) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            ids = [str(m.get("id", "")) for m in data.get("data", []) if isinstance(m, dict)]
            if ids:
                hit = "已匹配目标模型" if model in ids else f"未在列表见 {model}（可尝试调用）"
                return f"连接成功！接口与 API Key 有效（共 {len(ids)} 个模型，{hit}）"
            return f"连接成功！接口响应正常（{model}）"
        except HTTPError as e:
            err_body = e.read().decode("utf-8", "replace")[:200]
            if e.code in (401, 403):
                raise RuntimeError(f"API Key 无效或无访问权限（HTTP {e.code}）：{err_body}") from e
            # Some relays disable /models (404/405); fall back to 1-token chat completion probe
            if e.code in (404, 405):
                endpoint = base if base.endswith("/chat/completions") else (base + "/chat/completions")
                probe = json.dumps({"model": model, "messages": [{"role": "user", "content": "hi"}], "max_tokens": 1}).encode("utf-8")
                try:
                    req2 = Request(endpoint, probe, {**headers, "Content-Type": "application/json"})
                    with urlopen(req2, timeout=15) as resp2:
                        json.loads(resp2.read().decode("utf-8", "replace"))
                    return f"连接成功！已通过 1-token 实测验证（{model}）"
                except HTTPError as e2:
                    b2 = e2.read().decode("utf-8", "replace")[:200]
                    raise RuntimeError(f"接口探测失败（HTTP {e2.code}）：{b2}") from e2
            raise RuntimeError(f"接口返回异常（HTTP {e.code}）：{err_body}") from e
        except Exception as e:
            raise RuntimeError(f"无法连接到 {base}：{str(e)[:160]}") from e

    if provider == "ollama":
        base = (cfg.get("ollama_url") or "http://127.0.0.1:11434").strip().rstrip("/")
        model = (cfg.get("ai_model") or "").strip()
        if not model:
            raise RuntimeError("请先在「设置」中填写本地 Ollama 模型名称（如 qwen2.5:7b）。")
        opener = build_opener(ProxyHandler({}))
        try:
            with opener.open(Request(base + "/api/tags"), timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            names = [m.get("name", "") for m in data.get("models", [])]
            if names and not any(n == model or n.startswith(model + ":") for n in names):
                return f"Ollama 在线（提示：未在本地列表看到 {model}，已装：{', '.join(names[:5])}）"
            return f"本地 Ollama 已就绪（{model}）"
        except Exception as e:
            raise RuntimeError(f"无法连接本地 Ollama（{base}），请确认 Ollama 服务已启动。") from e

    raise RuntimeError(f"未知的 AI 后端类型：{provider}")


_NON_CHAT_RE = re.compile(r"(?:embed|embedding|whisper|tts|dall-e|moderation|rerank|bge-|text-similarity|audio-|realtime|transcribe|imagen|veo)", re.I)
_REASONING_RE = re.compile(r"(?:^o[134](?:[-.]|$)|gpt-5|deepseek-r|reasoner|thinking|gemini-2\.5|gemini-3|claude-(?:3\.7|4|sonnet-4|opus-4)|qwq|qwen3|grok-3-mini|r1)", re.I)


def is_reasoning_model(model_id: str) -> bool:
    return bool(_REASONING_RE.search(str(model_id or "")))


def list_models(cfg: dict) -> dict:
    """Auto-discover available models from OpenAI-compatible API (/models) or local Ollama (/api/tags)."""
    provider = (cfg.get("ai_provider") or "agy").lower()
    if provider == "openai":
        base = (cfg.get("api_base") or "").strip().rstrip("/")
        key = (cfg.get("api_key") or "").strip()
        if not base or not key:
            return {"ok": False, "error": "请先填写 API Base URL 与 API Key"}
        if not re.match(r"^https?://", base, re.I):
            return {"ok": False, "error": "API Base URL 需以 http:// 或 https:// 开头"}
        headers = {"Authorization": f"Bearer {key}", "User-Agent": "StudyInbox-Workbench/1.0"}
        clean_base = base[:-len("/chat/completions")] if base.endswith("/chat/completions") else base
        candidates = [clean_base + "/models"]
        if not re.search(r"/v\d+(?:beta\d*)?$", clean_base, re.I):
            candidates.append(clean_base + "/v1/models")

        last_err = ""
        used_base = clean_base
        data = None
        for url in candidates:
            try:
                req = Request(url, headers=headers)
                with urlopen(req, timeout=12) as resp:
                    data = json.loads(resp.read().decode("utf-8", "replace"))
                if url.endswith("/v1/models") and not clean_base.endswith("/v1"):
                    used_base = clean_base + "/v1"
                break
            except HTTPError as e:
                err_b = e.read().decode("utf-8", "replace")[:200]
                last_err = f"HTTP {e.code}: {err_b}"
                if e.code in (401, 403):
                    return {"ok": False, "error": f"API Key 无效或无权限（HTTP {e.code}）"}
                if e.code != 404:
                    break
            except Exception as e:
                last_err = str(e)[:160]
                break

        if not isinstance(data, dict):
            return {"ok": False, "error": f"无法自动获取模型列表（{last_err or '接口未返回 JSON'}），仍可手动输入模型名。"}

        raw_list = data.get("data") if isinstance(data.get("data"), list) else (data.get("models") if isinstance(data.get("models"), list) else [])
        ids = []
        seen = set()
        for item in raw_list:
            mid = str(item.get("id") or item.get("name") or "").strip() if isinstance(item, dict) else str(item or "").strip()
            if mid and mid not in seen:
                seen.add(mid)
                ids.append(mid)
        if not ids:
            return {"ok": False, "error": "接口已连通，但返回的模型列表为空，请手动输入模型名称。"}

        # Sort: chat/reasoning models first, then alphabetical; non-chat utility models at the bottom
        ids.sort(key=lambda m: (1 if _NON_CHAT_RE.search(m) else 0, 0 if is_reasoning_model(m) else 1, m.lower()))
        items = [{"id": m, "reasoning": is_reasoning_model(m)} for m in ids]
        return {"ok": True, "models": items, "count": len(items), "normalized_base": used_base}

    if provider == "ollama":
        base = (cfg.get("ollama_url") or "http://127.0.0.1:11434").strip().rstrip("/")
        opener = build_opener(ProxyHandler({}))
        try:
            with opener.open(Request(base + "/api/tags"), timeout=5) as resp:
                data = json.loads(resp.read().decode("utf-8", "replace"))
            ids = [str(m.get("name", "")).strip() for m in data.get("models", []) if m.get("name")]
            if not ids:
                return {"ok": False, "error": "Ollama 已在线，但尚未拉取本地模型（请先运行 ollama pull）"}
            items = [{"id": m, "reasoning": is_reasoning_model(m)} for m in ids]
            return {"ok": True, "models": items, "count": len(items)}
        except Exception as e:
            return {"ok": False, "error": f"无法连接本地 Ollama（{base}）：{str(e)[:120]}"}

    return {"ok": True, "models": [], "count": 0}


def _ask_openai_compat(cfg: dict, work: Path, images: list[Path], text: str, schema_obj: dict) -> dict:
    base = (cfg.get("api_base") or "").strip().rstrip("/")
    key = (cfg.get("api_key") or "").strip()
    model = (cfg.get("ai_model") or "").strip()
    if not base or not key or not model:
        raise RuntimeError("OpenAI 兼容 API 配置不完整，请检查 Base URL、API Key 与模型名称。")
    endpoint = base if base.endswith("/chat/completions") else (base + "/chat/completions")
    schema_hint = "\n\n【严格输出要求】仅返回一个合法 JSON 对象，不要包含 Markdown 代码块或任何额外解释，必须包含全部必需字段：" + json.dumps(schema_obj, ensure_ascii=False)

    if images:
        content = [{"type": "text", "text": text + schema_hint}]
        for im in images:
            p = work / im.name if not im.is_absolute() else im
            ext = p.suffix.lower()
            mime = "image/jpeg" if ext in (".jpg", ".jpeg") else ("image/webp" if ext == ".webp" else "image/png")
            b64 = base64.b64encode(p.read_bytes()).decode("ascii")
            content.append({"type": "image_url", "image_url": {"url": f"data:{mime};base64,{b64}"}})
    else:
        content = text + schema_hint

    body = {
        "model": model,
        "messages": [
            {"role": "system", "content": "You are a strict JSON generator. Return only valid JSON matching the requested schema."},
            {"role": "user", "content": content},
        ],
        "temperature": 0.2,
        "response_format": {"type": "json_object"},
    }
    effort = (cfg.get("reasoning_effort") or "").strip().lower()
    if effort in ("none", "low", "medium", "high"):
        body["reasoning_effort"] = effort
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer {key}",
        "User-Agent": "StudyInbox-Workbench/1.0",
    }

    last_err = ""
    for attempt in range(3):
        try:
            req = Request(endpoint, json.dumps(body, ensure_ascii=False).encode("utf-8"), headers)
            with urlopen(req, timeout=300) as resp:
                raw = json.loads(resp.read().decode("utf-8", "replace"))
            msg_content = raw["choices"][0]["message"]["content"]
            parsed = _extract_json_dict(msg_content, schema_obj)
            if parsed is not None:
                return parsed
            last_err = "模型返回内容不是合法 JSON：\n" + str(msg_content)[:1500]
        except HTTPError as e:
            err_body = e.read().decode("utf-8", "replace")[:1500]
            last_err = f"HTTP {e.code}: {err_body}"
            if e.code in (401, 403, 429):
                break
            # Gracefully strip unsupported optional fields on 400/422 and retry immediately
            if e.code in (400, 422):
                changed = False
                if "reasoning_effort" in body and re.search(r"reasoning|effort|unknown|unrecognized|extra|invalid", err_body, re.I):
                    body.pop("reasoning_effort", None)
                    changed = True
                if "temperature" in body and re.search(r"temperature", err_body, re.I):
                    body.pop("temperature", None)
                    changed = True
                if "response_format" in body and re.search(r"response_format|json_object", err_body, re.I):
                    body.pop("response_format", None)
                    changed = True
                if changed and attempt < 2:
                    continue
        except (URLError, TimeoutError, Exception) as e:
            last_err = str(e)
        if attempt == 0:
            body.pop("response_format", None)
            time.sleep(2)
        elif attempt == 1:
            if "reasoning_effort" in body:
                body.pop("reasoning_effort", None)
            else:
                break

    if re.search(r"429|rate limit|quota|insufficient|balance", last_err, re.I):
        raise RuntimeError("OpenAI 兼容 API 额度或速率受限：" + last_err[:160])
    raise RuntimeError("OpenAI 兼容 API 未返回完整合法 JSON：" + last_err[:160])


def _ask_ollama(cfg: dict, work: Path, images: list[Path], text: str, schema_obj: dict) -> dict:
    base = (cfg.get("ollama_url") or "http://127.0.0.1:11434").strip().rstrip("/")
    model = (cfg.get("ai_model") or "").strip()
    if not model:
        raise RuntimeError("请先在「设置」中填写 Ollama 模型名称。")
    schema_hint = "\n\n仅返回严格匹配以下 JSON Schema 的纯 JSON 对象：\n" + json.dumps(schema_obj, ensure_ascii=False)
    msg = {"role": "user", "content": text + schema_hint}
    if images:
        msg["images"] = [
            base64.b64encode((work / im.name if not im.is_absolute() else im).read_bytes()).decode("ascii")
            for im in images
        ]
    body = {"model": model, "messages": [msg], "stream": False, "format": "json", "options": {"temperature": 0.2}}
    effort = (cfg.get("reasoning_effort") or "").strip().lower()
    if effort == "none":
        body["think"] = False
    elif effort in ("low", "medium", "high"):
        body["think"] = True
    opener = build_opener(ProxyHandler({}))
    for attempt in range(2):
        req = Request(base + "/api/chat", json.dumps(body, ensure_ascii=False).encode("utf-8"), {"Content-Type": "application/json"})
        try:
            with opener.open(req, timeout=600) as resp:
                raw = json.loads(resp.read().decode("utf-8", "replace"))
            content = raw.get("message", {}).get("content", "")
            parsed = _extract_json_dict(content, schema_obj)
            if parsed is not None:
                return parsed
            raise RuntimeError("Ollama 返回内容不符合 JSON Schema：" + content[:200])
        except HTTPError as e:
            if attempt == 0 and "think" in body and e.code in (400, 422):
                body.pop("think", None)
                continue
            raise RuntimeError("本地 Ollama 调用失败：" + str(e)[:180]) from e
        except Exception as e:
            raise RuntimeError("本地 Ollama 调用失败：" + str(e)[:180]) from e


def _agy_sibling_model(ai_model: str) -> str:
    """Pick an alternate same-quota Antigravity Gemini serving model when the primary stream interrupts."""
    m = (ai_model or "").strip().lower()
    if "carbon" in m:
        return "gemini-4-neon-low" if m.endswith("-low") else "gemini-4-neon-medium"
    if "neon" in m or m.startswith("gemini"):
        return "gemini-4-carbon-low" if m.endswith("-low") else "gemini-4-carbon-medium"
    return ai_model


def _sleep_cancelable(seconds: float, cancel_check=None) -> None:
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        if cancel_check and cancel_check():
            raise InterruptedError("SKIP_REQUESTED")
        time.sleep(min(0.4, max(0.05, end - time.monotonic())))


def _dispatch_provider(cfg: dict, work: Path, images: list[Path], text: str, schema_obj: dict,
                       put_fn, agy_resolver=None, run_fn=None, cancel_check=None, say_fn=None) -> dict:
    provider = (cfg.get("ai_provider") or "agy").lower()
    if provider == "openai":
        return _ask_openai_compat(cfg, work, images, text, schema_obj)
    if provider == "ollama":
        return _ask_ollama(cfg, work, images, text, schema_obj)

    # Default: Antigravity CLI (agy)
    schema_file = work / "format.json"
    prompt_file = work / "prompt.txt"
    put_fn(schema_file, schema_obj)
    clean_text = text.replace("\x00", "")
    prompt_file.write_text(clean_text, encoding="utf-8")
    ai_model = cfg.get("ai_model") or "gemini-4-neon-medium"
    sibling_model = _agy_sibling_model(ai_model)
    compact_schema = json.dumps(schema_obj, ensure_ascii=False, separators=(",", ":"))

    # For text-only batches within safe Windows argv size, pass prompt inline to avoid an extra read_file tool turn
    use_direct = (not images) and len(clean_text) <= 14000
    if images:
        img_list = "\n".join("- " + str((work / im.name).resolve()) for im in images)
        short_prompt = (
            f"Use read_file to read {prompt_file.resolve()} and every image listed below, then follow the instructions in prompt.txt strictly.\n"
            f"Do NOT call any tool other than read_file on these exact files, do NOT run commands, do NOT modify files.\n"
            f"Images:\n{img_list}\nReturn strictly valid JSON matching the output schema."
        )
        relaxed_prompt = (
            f"Use read_file to read {prompt_file.resolve()}, {schema_file.resolve()}, and every image listed below, then follow the instructions in prompt.txt strictly.\n"
            f"Do NOT call any tool other than read_file on these exact files, do NOT run commands, do NOT modify files.\n"
            f"Images:\n{img_list}\nOutput ONLY one raw valid JSON object (no markdown code fences, no extra prose) strictly conforming to format.json."
        )
    elif use_direct:
        short_prompt = (
            "Do NOT call any tools (no read_file, no commands, no file edits). "
            "Analyze the content below directly and return strictly valid JSON matching the output schema.\n\n"
            + clean_text
        )
        relaxed_prompt = (
            "Do NOT call any tools (no read_file, no commands, no file edits). "
            "Output ONLY one raw valid JSON object (no markdown code fences, no extra prose) strictly matching this JSON Schema:\n"
            + compact_schema
            + "\n\n"
            + clean_text
        )
    else:
        short_prompt = (
            f"Use read_file to read {prompt_file.resolve()}, then follow the instructions in prompt.txt strictly.\n"
            f"Do NOT call any tool other than read_file on prompt.txt, do NOT run commands, do NOT modify files.\n"
            f"Return strictly valid JSON matching the output schema."
        )
        relaxed_prompt = (
            f"Use read_file to read {prompt_file.resolve()} and {schema_file.resolve()}, then follow the instructions in prompt.txt strictly.\n"
            f"Do NOT call any tool other than read_file on prompt.txt and format.json, do NOT run commands, do NOT modify files.\n"
            f"Output ONLY one raw valid JSON object (no markdown code fences, no extra prose) strictly conforming to format.json."
        )

    exe = agy_resolver() if agy_resolver else agy_exe()
    effort = (cfg.get("reasoning_effort") or "").strip().lower()

    def _build_args(model_name: str, relaxed: bool) -> list[str]:
        base = [
            exe, "--disable-slash-commands", "--model", model_name, "--output-format", "json",
            "--add-dir", str(work.resolve()), "--dangerously-skip-permissions",
        ]
        if effort in ("none", "low", "medium", "high"):
            base.extend(["--effort", effort])
        if relaxed:
            return [*base, "--print", relaxed_prompt]
        return [*base, "--json-schema", str(schema_file.resolve()), "--print", short_prompt]

    last_err = ""
    interrupted_hits = 0
    runner = run_fn or subprocess.run
    backoffs = (10, 18, 25)
    for attempt in range(4):
        if cancel_check and cancel_check():
            raise InterruptedError("SKIP_REQUESTED")
        if attempt >= 2 and interrupted_hits == 0:
            break
        use_sibling = (attempt >= 2 and interrupted_hits >= 1 and sibling_model != ai_model)
        use_relaxed = (attempt == 3 and interrupted_hits >= 1)
        cur_model = sibling_model if use_sibling else ai_model
        if attempt == 2 and use_sibling and say_fn:
            say_fn(f"Antigravity 主节点（{ai_model}）连续流式中断，自动切至同级备用节点（{cur_model}）重试…")
        elif attempt == 3 and use_relaxed and say_fn:
            say_fn(f"切换为纯 JSON 直出模式（{cur_model}）再次重试…")
        args = _build_args(cur_model, use_relaxed)
        if cancel_check and runner is _REAL_SUBPROCESS_RUN:
            proc = subprocess.Popen(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, cwd=work, stdin=subprocess.DEVNULL)
            deadline = time.monotonic() + 1200
            out_b, err_b = b"", b""
            while True:
                if cancel_check():
                    try:
                        proc.terminate()
                        proc.wait(timeout=3)
                    except Exception:
                        try:
                            proc.kill()
                        except Exception:
                            pass
                    raise InterruptedError("SKIP_REQUESTED")
                try:
                    out_b, err_b = proc.communicate(timeout=0.4)
                    break
                except subprocess.TimeoutExpired:
                    if time.monotonic() > deadline:
                        proc.kill()
                        raise TimeoutError("Antigravity CLI 调用超时")
            r = subprocess.CompletedProcess(args, proc.returncode, out_b, err_b)
        else:
            r = runner(args, stdout=subprocess.PIPE, stderr=subprocess.PIPE, timeout=1200, cwd=work, stdin=subprocess.DEVNULL)
        stdout = r.stdout.decode("utf-8", "replace")
        stderr = r.stderr.decode("utf-8", "replace")
        try:
            payload = json.loads(stdout)
        except Exception:
            payload = None
        if isinstance(payload, dict) and payload.get("status") == "SUCCESS":
            recovered = _try_extract_agy_json(payload, schema_obj, strict_req=use_relaxed)
            if recovered is not None:
                return recovered
        is_interrupted = isinstance(payload, dict) and (
            "interrupted" in str(payload.get("error", "")).lower()
            or str(payload.get("finished_reason", "")).lower() == "interrupted"
        )
        if is_interrupted:
            interrupted_hits += 1
            recovered = _try_extract_agy_json(payload, schema_obj, strict_req=True)
            if recovered is not None:
                return recovered
        last_err = (payload.get("error", "") if isinstance(payload, dict) else "") + "\n" + stderr + "\n" + stdout[-2000:]
        if re.search(r"usage limit|rate limit|quota|429", last_err, re.I):
            break
        next_will_run = (attempt < 1) or (attempt < 3 and interrupted_hits >= 1)
        if next_will_run and runner is _REAL_SUBPROCESS_RUN:
            _sleep_cancelable(backoffs[min(attempt, len(backoffs) - 1)], cancel_check)
    if re.search(r"usage limit|rate limit|quota|429", last_err, re.I):
        msg = "账号额度或速率限制"
    elif interrupted_hits > 0 or "interrupted" in last_err.lower():
        msg = "服务端连续流式中断（interrupted），已尝试同级节点切换与纯 JSON 降级，稍后将自动断点续传"
    else:
        msg = "请检查 Antigravity CLI (agy) 登录与联网状态"
    err = RuntimeError("Antigravity (Gemini) 未生成完整结果。" + msg)
    err._detail = last_err  # type: ignore[attr-defined]
    raise err


def ask_ai(cfg: dict, db_dir: Path, work: Path, images: list[Path], text: str, schema_obj: dict,
           put_fn, agy_resolver=None, run_fn=None, cancel_check=None, say_fn=None) -> dict:
    """Dispatch structured AI prompt with optional automatic fallback failover on rate-limit/error."""
    if cancel_check and cancel_check():
        raise InterruptedError("SKIP_REQUESTED")
    err_log = db_dir / "last_ai_error.log"
    primary_prov = (cfg.get("ai_provider") or "agy").lower()
    primary_model = (cfg.get("ai_model") or "gemini-4-neon-medium").strip()

    try:
        res = _dispatch_provider(cfg, work, images, text, schema_obj, put_fn, agy_resolver, run_fn, cancel_check, say_fn=say_fn)
        err_log.unlink(missing_ok=True)
        return res
    except InterruptedError:
        raise
    except Exception as primary_err:
        fb_prov = (cfg.get("fallback_provider") or "").strip().lower()
        fb_model = (cfg.get("fallback_model") or "").strip()
        if fb_prov or fb_model:
            eff_prov = fb_prov or primary_prov
            eff_model = fb_model or primary_model
            if (eff_prov, eff_model) != (primary_prov, primary_model):
                if say_fn:
                    say_fn(f"主模型（{primary_prov}/{primary_model}）暂不可用，自动切换至备用模型（{eff_prov}/{eff_model}）重试…")
                fb_cfg = dict(cfg)
                fb_cfg["ai_provider"] = eff_prov
                fb_cfg["ai_model"] = eff_model
                try:
                    res = _dispatch_provider(fb_cfg, work, images, text, schema_obj, put_fn, agy_resolver, run_fn, cancel_check, say_fn=say_fn)
                    err_log.unlink(missing_ok=True)
                    return res
                except InterruptedError:
                    raise
                except Exception as fb_err:
                    detail = f"[Primary {primary_prov}/{primary_model}]\n{getattr(primary_err, '_detail', str(primary_err))}\n\n[Fallback {eff_prov}/{eff_model}]\n{getattr(fb_err, '_detail', str(fb_err))}"
                    try:
                        err_log.write_text(detail[-8000:], encoding="utf-8")
                    except OSError:
                        pass
                    raise RuntimeError(f"主模型与备用模型（{eff_prov}/{eff_model}）均调用失败：{str(fb_err)[:140]}") from fb_err
        detail = getattr(primary_err, "_detail", str(primary_err))
        try:
            err_log.write_text(str(detail)[-8000:], encoding="utf-8")
        except OSError:
            pass
        raise
