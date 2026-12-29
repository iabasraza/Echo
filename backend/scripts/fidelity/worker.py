"""Local-only MLX worker. Load once in the Python environment containing mlx-lm."""
import json
import sys
from importlib.metadata import version
from pathlib import Path

from mlx_lm import generate, load
from mlx_lm.sample_utils import make_sampler


def main():
    directory = Path(sys.argv[1]).resolve(strict=True)
    model, tokenizer = load(str(directory))
    print(json.dumps({name: version(name) for name in ("mlx", "mlx-lm", "transformers")}), flush=True)
    for line in sys.stdin:
        messages = json.loads(line)
        prompt = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True)
        answer = generate(model, tokenizer, prompt=prompt, sampler=make_sampler(temp=0), max_tokens=600)
        print(json.dumps({"text": answer, "input": len(prompt),
                          "output": len(tokenizer.encode(answer, add_special_tokens=False))}), flush=True)


if __name__ == "__main__":
    main()
