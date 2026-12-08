import json
import os
import re
import subprocess
from dataclasses import dataclass, field
from typing import Literal
from urllib.parse import urlsplit

import httpx


LLMBackend = Literal["local", "gemini", "deepseek"]
_GEMINI_URL = "https://generativelanguage.googleapis.com/v1beta"
_DEFAULT_GEMINI_MODEL = "gemini-3.1-flash-lite"
_LOCAL_URL = "http://127.0.0.1:11434"
_WINDOWS_CURL = "/mnt/c/Windows/System32/curl.exe"
_WINDOWS_LOCAL_URLS = {_LOCAL_URL, "http://localhost:11434"}


class LLMError(RuntimeError):
    pass


class LLMConfigurationError(LLMError):
    pass


# Preserve the public exception names used by Ollama-only Python clients.
OllamaError = LLMError
OllamaConfigurationError = LLMConfigurationError


def _provider_timeout(variable: str) -> float:
    try:
        timeout = float(os.getenv(variable, "120"))
    except ValueError:
        timeout = 0
    if not 0 < timeout < float("inf"):
        raise LLMConfigurationError(f"{variable} phải là số dương.")
    return timeout


def _windows_ollama_request(path: str, payload: dict | None, timeout: float) -> httpx.Response:
    # WSL NAT has a separate loopback interface. curl.exe uses the Windows one.
    url = f"{_LOCAL_URL}/api/{path}"
    args = [
        _WINDOWS_CURL, "-q", "--noproxy", "*", "--silent", "--show-error",
        "--connect-timeout", str(min(timeout, 3)), "--max-time", str(timeout),
        "--write-out", "\n%{http_code}",
    ]
    body = None
    if payload is not None:
        args.extend(("--header", "Content-Type: application/json", "--data-binary", "@-"))
        body = json.dumps(payload).encode("utf-8")
    try:
        result = subprocess.run(
            [*args, url], input=body, capture_output=True, timeout=timeout + 2, check=False,
        )
    except subprocess.TimeoutExpired:
        raise LLMError("Ollama Windows phản hồi quá thời gian chờ.") from None
    except OSError:
        raise LLMError("Không thể gọi curl.exe từ WSL để kết nối Ollama Windows.") from None
    if result.returncode == 28:
        raise LLMError("Ollama Windows phản hồi quá thời gian chờ.")
    if result.returncode:
        raise LLMError("Không kết nối được với Ollama Windows ở 127.0.0.1:11434.")
    content, _, status = result.stdout.rpartition(b"\n")
    request = httpx.Request("GET" if payload is None else "POST", url)
    return httpx.Response(int(status), content=content, request=request)


def _cloud_model(name: str) -> bool:
    return name.casefold().removesuffix(":latest").endswith((":cloud", "-cloud"))


@dataclass(frozen=True)
class OllamaEndpoint:
    base_url: str
    timeout: float

    @classmethod
    def from_env(cls, backend: Literal["local"] = "local") -> "OllamaEndpoint":
        if backend != "local":
            raise LLMConfigurationError("Ollama chỉ hỗ trợ chế độ Local.")
        timeout = _provider_timeout("OLLAMA_TIMEOUT_SECONDS")
        url = os.getenv("OLLAMA_LOCAL_URL", _LOCAL_URL).strip().rstrip("/").removesuffix("/api")
        try:
            parsed = urlsplit(url)
            if (
                parsed.scheme not in {"http", "https"} or not parsed.hostname
                or parsed.username or parsed.password or parsed.query or parsed.fragment
                or parsed.hostname.rstrip(".").lower() in {"ollama.com", "www.ollama.com"}
            ):
                raise ValueError
            _ = parsed.port
        except ValueError:
            raise LLMConfigurationError("OLLAMA_LOCAL_URL phải là địa chỉ HTTP(S) của Ollama Local.") from None
        return cls(url, timeout)

    def request(self, path: str, payload: dict | None = None) -> dict:
        timeout = min(self.timeout, 8) if payload is None else self.timeout
        try:
            try:
                with httpx.Client(timeout=timeout, trust_env=False) as client:
                    url = f"{self.base_url}/api/{path}"
                    response = client.get(url) if payload is None else client.post(url, json=payload)
            except httpx.ConnectError:
                if not (
                    self.base_url in _WINDOWS_LOCAL_URLS
                    and os.getenv("WSL_DISTRO_NAME") and path in {"tags", "chat"}
                ):
                    raise
                response = _windows_ollama_request(path, payload, timeout)
            response.raise_for_status()
            data = response.json()
        except httpx.HTTPStatusError as error:
            raise LLMError(f"Ollama trả HTTP {error.response.status_code}.") from None
        except httpx.TimeoutException:
            raise LLMError("Ollama phản hồi quá thời gian chờ.") from None
        except (httpx.RequestError, httpx.InvalidURL):
            raise LLMError("Không kết nối được với Ollama.") from None
        except ValueError:
            raise LLMError("Ollama trả dữ liệu không hợp lệ.") from None
        if not isinstance(data, dict):
            raise LLMError("Phản hồi Ollama không hợp lệ.")
        return data

    def list_models(self) -> list[str]:
        models = self.request("tags").get("models")
        if not isinstance(models, list):
            raise LLMError("Ollama không trả danh sách model hợp lệ.")
        names = set()
        for item in models:
            if not isinstance(item, dict):
                continue
            name = item.get("name") or item.get("model")
            if not isinstance(name, str) or not name:
                continue
            if _cloud_model(name) or item.get("remote_host") or item.get("remote_model"):
                continue
            names.add(name)
        return sorted(names, key=str.casefold)


@dataclass(frozen=True)
class OllamaClient:
    endpoint: OllamaEndpoint
    model: str

    def complete(
        self, *, instructions: str, prompt: str, max_output_tokens: int,
        response_schema: dict | None = None,
    ) -> str:
        model = self.model
        if _cloud_model(model):
            raise LLMConfigurationError("Hãy chọn một model đã cài trên Ollama Local.")
        installed = self.endpoint.list_models()
        if model not in installed and ":" not in model.rsplit("/", 1)[-1]:
            model += ":latest"
        if model not in installed:
            raise LLMConfigurationError("Model đã chọn không có trong danh sách Ollama Local.")

        payload = {
            "model": model,
            "messages": [
                {"role": "system", "content": instructions},
                {"role": "user", "content": prompt},
            ],
            "stream": False,
            "think": False,
            "options": {"num_predict": max_output_tokens},
        }
        payload["format"] = response_schema if response_schema is not None else "json"
        if response_schema is not None:
            payload["options"]["temperature"] = 0
        message = self.endpoint.request("chat", payload).get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMError("Ollama chưa trả nội dung cho phản hồi.")
        return content


@dataclass(frozen=True)
class GeminiEndpoint:
    model: str
    timeout: float
    api_key: str = field(repr=False)

    @classmethod
    def from_env(cls) -> "GeminiEndpoint":
        key = os.getenv("GEMINI_API_KEY", "").strip()
        if not key:
            raise LLMConfigurationError("Cần đặt GEMINI_API_KEY trên server để dùng Google Gemini.")
        model = (os.getenv("GEMINI_MODEL") or _DEFAULT_GEMINI_MODEL).strip().removeprefix("models/")
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", model):
            raise LLMConfigurationError("GEMINI_MODEL phải là mã model Gemini hợp lệ.")
        return cls(model, _provider_timeout("GEMINI_TIMEOUT_SECONDS"), key)

    def request(self, payload: dict | None = None) -> dict:
        url = f"{_GEMINI_URL}/models/{self.model}"
        timeout = min(self.timeout, 8.0) if payload is None else self.timeout
        try:
            with httpx.Client(timeout=timeout, headers={"x-goog-api-key": self.api_key}) as client:
                response = client.get(url) if payload is None else client.post(f"{url}:generateContent", json=payload)
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            message = "Hãy kiểm tra hạn mức trong Google AI Studio." if status == 429 else ""
            raise LLMError(f"Google Gemini trả HTTP {status}. {message}".strip()) from None
        except httpx.TimeoutException:
            raise LLMError("Google Gemini phản hồi quá thời gian chờ.") from None
        except httpx.RequestError:
            raise LLMError("Không kết nối được với Google Gemini.") from None
        except ValueError:
            raise LLMError("Google Gemini trả dữ liệu không hợp lệ.") from None
        if not isinstance(data, dict):
            raise LLMError("Google Gemini trả dữ liệu không hợp lệ.")
        return data

    def list_models(self) -> list[str]:
        data = self.request()
        methods = data.get("supportedGenerationMethods")
        if not isinstance(methods, list) or "generateContent" not in methods:
            raise LLMError("Model Gemini đã cấu hình không hỗ trợ tạo phản hồi văn bản.")
        return [self.model]


@dataclass(frozen=True)
class GeminiClient:
    endpoint: GeminiEndpoint

    @property
    def model(self) -> str:
        return self.endpoint.model

    def complete(
        self, *, instructions: str, prompt: str, max_output_tokens: int,
        response_schema: dict | None = None,
    ) -> str:
        config = {"maxOutputTokens": max_output_tokens, "responseMimeType": "application/json"}
        if response_schema is not None:
            config["responseJsonSchema"] = response_schema
        data = self.endpoint.request({
            "systemInstruction": {"parts": [{"text": instructions}]},
            "contents": [{"role": "user", "parts": [{"text": prompt}]}],
            "generationConfig": config,
        })
        candidates = data.get("candidates")
        candidate = candidates[0] if isinstance(candidates, list) and candidates else None
        if not isinstance(candidate, dict):
            raise LLMError("Google Gemini chưa trả nội dung cho phản hồi.")
        if candidate.get("finishReason") == "MAX_TOKENS":
            raise LLMError("Google Gemini đã chạm giới hạn độ dài phản hồi.")
        if candidate.get("finishReason") not in (None, "STOP"):
            raise LLMError("Google Gemini chưa hoàn tất phản hồi.")
        content = candidate.get("content")
        parts = content.get("parts") if isinstance(content, dict) else None
        text = "".join(
            part["text"] for part in (parts if isinstance(parts, list) else [])
            if isinstance(part, dict) and not part.get("thought") and isinstance(part.get("text"), str)
        )
        if not text.strip():
            raise LLMError("Google Gemini chưa trả nội dung cho phản hồi.")
        return text


@dataclass(frozen=True)
class DeepSeekClient:
    model: str
    timeout: float
    api_key: str = field(repr=False)

    @classmethod
    def from_env(cls) -> "DeepSeekClient":
        key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not key:
            raise LLMConfigurationError("Cần đặt DEEPSEEK_API_KEY trên server để dùng DeepSeek.")
        model = (os.getenv("DEEPSEEK_MODEL") or "deepseek-flash").strip()
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,199}", model):
            raise LLMConfigurationError("DEEPSEEK_MODEL không hợp lệ.")
        return cls(model, _provider_timeout("DEEPSEEK_TIMEOUT_SECONDS"), key)

    def list_models(self) -> list[str]:
        return [self.model]

    def complete(self, *, instructions: str, prompt: str, max_output_tokens: int,
                 response_schema: dict | None = None) -> str:
        system = instructions + "\nTrả lời bằng JSON hợp lệ."
        if response_schema is not None:
            system += "\nJSON schema: " + json.dumps(response_schema, ensure_ascii=False)
        payload = {"model": self.model, "messages": [
            {"role": "system", "content": system}, {"role": "user", "content": prompt}],
            "max_tokens": max_output_tokens, "stream": False, "thinking": {"type": "disabled"},
            "response_format": {"type": "json_object"}}
        try:
            with httpx.Client(timeout=self.timeout) as client:
                response = client.post("https://api.deepseek.com/chat/completions", json=payload,
                                       headers={"Authorization": f"Bearer {self.api_key}"})
                response.raise_for_status()
                data = response.json()
        except httpx.HTTPStatusError as error:
            raise LLMError(f"DeepSeek trả HTTP {error.response.status_code}.") from None
        except httpx.TimeoutException:
            raise LLMError("DeepSeek phản hồi quá thời gian chờ.") from None
        except httpx.RequestError:
            raise LLMError("Không kết nối được với DeepSeek.") from None
        except ValueError:
            raise LLMError("DeepSeek trả dữ liệu không hợp lệ.") from None
        choices = data.get("choices") if isinstance(data, dict) else None
        choice = choices[0] if isinstance(choices, list) and choices else None
        if not isinstance(choice, dict) or choice.get("finish_reason") not in (None, "stop"):
            raise LLMError("DeepSeek chưa hoàn tất phản hồi.")
        message = choice.get("message")
        content = message.get("content") if isinstance(message, dict) else None
        if not isinstance(content, str) or not content.strip():
            raise LLMError("DeepSeek chưa trả nội dung cho phản hồi.")
        return content


def build_llm_client_from_env(
    *, backend: LLMBackend | None = None, model: str | None = None,
) -> OllamaClient | GeminiClient | DeepSeekClient | None:
    chosen_backend = backend or os.getenv("LLM_BACKEND") or os.getenv("OLLAMA_BACKEND", "local")
    if chosen_backend == "deepseek":
        client = DeepSeekClient.from_env()
        if model is not None and model != client.model:
            raise LLMConfigurationError("Model đã chọn phải khớp với DEEPSEEK_MODEL trên server.")
        return client
    if chosen_backend == "gemini":
        endpoint = GeminiEndpoint.from_env()
        if model is not None and model.removeprefix("models/") != endpoint.model:
            raise LLMConfigurationError("Model đã chọn phải khớp với GEMINI_MODEL trên server.")
        return GeminiClient(endpoint)
    if chosen_backend != "local":
        raise LLMConfigurationError("LLM_BACKEND phải là local, gemini hoặc deepseek.")
    chosen_model = (model if model is not None else os.getenv("OLLAMA_MODEL", "")).strip()
    return OllamaClient(OllamaEndpoint.from_env(), chosen_model) if chosen_model else None
