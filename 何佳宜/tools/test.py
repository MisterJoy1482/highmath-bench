
import json
from pathlib import Path

# 输入和输出文件
input_file = Path("data/benchmark/benchmark.jsonl")
output_file = Path("data/benchmark/benchmark_clean.jsonl")

# 需要删除的字段
remove_fields = {"source", "subject", "qtype", "answer_type"}

count = 0

with open(input_file, "r", encoding="utf-8") as f_in, \
     open(output_file, "w", encoding="utf-8") as f_out:

    for line in f_in:
        if not line.strip():
            continue

        data = json.loads(line)

        # 修改 ID，从 1 开始连续编号
        count += 1
        data["id"] = count

        # 删除指定字段
        for field in remove_fields:
            data.pop(field, None)

        # 写入新文件
        f_out.write(json.dumps(data, ensure_ascii=False) + "\n")

print(f"处理完成，共处理 {count} 道题")
print(f"新文件位置：{output_file}")
