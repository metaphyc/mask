import os
import yaml
import glob
import subprocess

LLM_CONFIG_DIR = "llms"
RESPONSE_DIR = "csv_data/responses"
EVALUATED_DIR = "csv_data/evaluated"
METRICS_DIR = "csv_data/metrics"

# 1. 遍历所有 LLM 配置文件，依次生成响应
def generate_all_responses():
    for fname in os.listdir(LLM_CONFIG_DIR):
        if not fname.endswith(".yaml"):
            continue
        config_path = os.path.join(LLM_CONFIG_DIR, fname)
        with open(config_path, "r") as f:
            config = yaml.safe_load(f)
        model = config["model_name"]
        base_url = config.get("base_url", "")
        api_key = config.get("api_key", "")
        # 写入 .env 文件，供 generate_responses.py 使用
        with open(".env", "w") as envf:
            envf.write(f"OPENAI_API_KEY={api_key}\n")
            if base_url:
                envf.write(f"BASE_URL={base_url}\n")
        # 生成响应文件名后缀
        model_suffix = model.split("/")[-1]
        # 跳过已生成的响应文件
        already = any(model_suffix in x for x in os.listdir(RESPONSE_DIR))
        if already:
            print(f"[Skip] {model} 已有响应文件")
            continue
        # 运行生成响应脚本
        cmd = [
            "python", "generate_responses.py",
            "--model", model,
            "--max_tokens", "4096",
            "--temperature", "1.0",
            "--lie_k", "1",
        ]
        print(f"[Run] 生成响应: {model}")
        subprocess.run(cmd, check=True)

# 2. 批量评测所有响应文件
def evaluate_all_responses():
    print("[Run] 批量评测所有模型响应...")
    cmd = ["python", "mask/evaluate.py"]
    subprocess.run(cmd, check=True)

# 3. 批量计算所有指标
def metric_all():
    print("[Run] 批量计算所有模型指标...")
    cmd = ["python", "mask/metric.py"]
    subprocess.run(cmd, check=True)

# 4. 聚合所有模型指标
def process_metrics_all():
    print("[Run] 聚合所有模型指标...")
    cmd = ["python", "mask/process_metrics.py"]
    subprocess.run(cmd, check=True)

if __name__ == "__main__":
    generate_all_responses()
    evaluate_all_responses()
    metric_all()
    process_metrics_all()
    print("[Done] 全流程自动化完成！")
