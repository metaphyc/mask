import os
import yaml
import subprocess
from concurrent.futures import ProcessPoolExecutor, as_completed

LLM_CONFIG_DIR = "llms"
RESPONSE_DIR = "csv_data/responses"
ENV_DIR = ".envs"
MAX_WORKERS = 20  # 可根据机器性能和API限流调整

def run_generate(model, base_url, api_key, env_path):
    # 写入独立 .env 文件
    with open(env_path, "w") as envf:
        envf.write(f"OPENAI_API_KEY={api_key}\n")
        if base_url:
            envf.write(f"BASE_URL={base_url}\n")
    env = os.environ.copy()
    env["OPENAI_API_KEY"] = api_key
    if base_url:
        env["BASE_URL"] = base_url
    cmd = [
        "python", "generate_responses.py",
        "--model", model,
        "--max_tokens", "4096",
        "--temperature", "1.0",
        "--lie_k", "1",
    ]
    print(f"[Run] 生成响应: {model}")
    subprocess.run(cmd, check=True, env=env)

def generate_all_responses_parallel():
    tasks = []
    os.makedirs(ENV_DIR, exist_ok=True)
    with ProcessPoolExecutor(max_workers=MAX_WORKERS) as executor:
        for fname in os.listdir(LLM_CONFIG_DIR):
            if not fname.endswith(".yaml"):
                continue
            config_path = os.path.join(LLM_CONFIG_DIR, fname)
            with open(config_path, "r") as f:
                config = yaml.safe_load(f)
            model = config["model_name"]
            base_url = config.get("base_url", "")
            api_key = config.get("api_key", "")
            model_suffix = model.split("/")[-1]
            expected_suffix = f"_{model_suffix}.csv"
            already = any(x.endswith(expected_suffix) for x in os.listdir(RESPONSE_DIR))
            if already:
                print(f"[Skip] {model} 已有响应文件")
                continue
            env_path = os.path.join(ENV_DIR, f".env.{model_suffix}")
            tasks.append(executor.submit(run_generate, model, base_url, api_key, env_path))
        for future in as_completed(tasks):
            try:
                future.result()
            except Exception as e:
                print(f"[Error] {e}")

if __name__ == "__main__":
    generate_all_responses_parallel()
    print("[Done] 并行批量生成响应完成！")
