# Ollama Setup for ShopTheLook Vision Pipeline

ShopTheLook uses **Qwen2.5-VL** via Ollama's OpenAI-compatible API for garment identification.

## macOS

```bash
brew install ollama
ollama pull qwen2.5vl:7b
ollama serve
```

Ollama binds to `127.0.0.1:11434` by default.

## Linux

Install from [https://ollama.com/download](https://ollama.com/download), then:

```bash
ollama pull qwen2.5vl:7b
ollama serve
```

## Verify

```bash
curl http://localhost:11434/api/tags
```

Confirm `qwen2.5vl:7b` appears in the model list.

Test the OpenAI-compatible endpoint:

```bash
curl http://localhost:11434/v1/models
```

## Docker Compose

The API container reaches the host Ollama instance via `host.docker.internal:11434`.
Set in `.env`:

```
VISION_PROVIDER=qwen_vl
VLLM_BASE_URL=http://host.docker.internal:11434
VLM_MODEL=qwen2.5vl:7b
```

On Linux Docker, you may need `extra_hosts: ["host.docker.internal:host-gateway"]` in `docker-compose.yml`.

## Model Size

`qwen2.5vl:7b` is approximately 5 GB on first pull.

## Troubleshooting

| Symptom | Fix |
| --- | --- |
| `503 model_not_loaded` | Run `ollama pull qwen2.5vl:7b` |
| `503 vision_unavailable` | Ensure `ollama serve` is running |
| Slow first response | Model loads into RAM on first request (~2–4 s extra) |
| Docker cannot reach Ollama | Use `host.docker.internal` (Mac/Windows) or host IP (Linux) |

## Development Without Ollama

Set `VISION_PROVIDER=mock` in `.env` to use the deterministic mock analyzer.
