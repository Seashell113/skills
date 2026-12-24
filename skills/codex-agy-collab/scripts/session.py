#!/usr/bin/env python3
"""Run one delegated turn. Each local receipt reserves exactly one task/turn."""
import argparse
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import uuid


def check(ok, message):
    if not ok:
        raise ValueError(message)


def workspace(write, state):
    cwd = Path.cwd().resolve()

    def git(*args):
        return subprocess.run(["git", *args], capture_output=True, encoding="utf-8").stdout.strip()

    root = git("rev-parse", "--show-toplevel") if shutil.which("git") else ""
    branch = git("symbolic-ref", "--short", "-q", "HEAD") if root else ""
    if root:
        check(Path(root).resolve() not in state.parents, "回执目录需在目标仓库之外")
    if write:
        trees = git("worktree", "list", "--porcelain").splitlines() if root else []
        check(branch and cwd == Path(root).resolve() and trees and trees[0].startswith("worktree "),
              "写入需在独立 Git worktree 根和专用分支执行")
        main = Path(trees[0][9:]).resolve()
        check(main not in state.parents, "回执目录需在主工作树之外")
        roots = [cwd, *(Path(os.environ[k]).resolve() for k in ("TEMP", "TMP", "TMPDIR") if os.getenv(k))]
        if os.name != "nt":
            roots.append(Path("/tmp").resolve())
        for path in roots:
            check(path != main and path not in main.parents and main not in path.parents,
                  "工作目录或临时可写根与主工作树重叠，停止写入")
    return dict(cwd=str(cwd), branch=branch, head=git("rev-parse", "--verify", "HEAD") if root else "")


def command(job, prompt):
    target = job["to"]
    binary = shutil.which(target)
    if not binary and sys.platform == "darwin":
        fallback = (["/Applications/ChatGPT.app/Contents/Resources/codex-cli/CodexCLI.app/Contents/MacOS/codex"]
                    if target == "codex" else [str(Path.home() / ".local/bin/agy")])
        fallback += [f"/opt/homebrew/bin/{target}", f"/usr/local/bin/{target}"]
        binary = next((p for p in fallback if shutil.which(p)), None)
    check(binary and Path(binary).suffix.lower() not in (".cmd", ".bat"),
          "需可执行的官方 CLI，Windows .cmd 转用原生 PowerShell 规程")
    prompt = "直接返回本轮结果，禁止再委派或跨宿主调用。" + (
        "仅允许在当前隔离工作树内修改以下范围：" + job["write"] + "。禁止 Git 写操作和修改主树。"
        if job["write"] else "只读，禁止修改文件、创建计划或 artifact。"
    ) + "\n" + prompt
    sid = job.get("id")
    if target == "agy":
        args = [binary]
        if job["agy_mode"] == "plan":
            args += ["--mode", "plan", "--sandbox"]
        args += ["--model", job["model"], "--output-format", "json"]
        if sid:
            args += ["--conversation", sid]
        return args + ["-p", prompt + "\n如本轮必需的原件或工具被拒，停止并以 DENIED 开头说明缺项，不猜测。"], None
    args = [binary, "exec", "--json", "-s", "workspace-write" if job["write"] else "read-only",
            "-m", job["model"], "-c", "approval_policy=never", "-c", "notify=[]",
            "-c", "model_reasoning_effort=" + job["effort"], "-C", job["cwd"]]
    if job["write"]:
        args += ["-c", "sandbox_workspace_write.writable_roots=[]"]
    if sid:
        args += ["resume", sid]
    return args + ["-"], prompt


def valid_id(value):
    check(isinstance(value, str) and str(uuid.UUID(value)) == value and uuid.UUID(value).int, "无有效会话 ID")
    return value


def parse(target, output, stderr=""):
    if target == "agy":
        result = json.loads(output)
        check(isinstance(result, dict), "agy 回执格式错误")
        # Quoting a diagnostic in the answer is not a tool failure.
        answer = result.pop("response", None)
        check(not re.search(r"auto-denied|no output produced", stderr + json.dumps(result), re.I),
              "检测到拒权或无输出")
        check(result.get("status") == "SUCCESS" and not result.get("denied_actions") and not result.get("error"),
              "agy 拒权或未成功")
        # Explicit deny rules can leave denied_actions empty even on SUCCESS.
        check(not isinstance(answer, str) or not re.match(r"\s*[*`]*DENIED\b", answer, re.I),
              "agy 未能读取必需材料或使用工具")
        return result.get("conversation_id"), answer, result.get("usage")
    events = [json.loads(line) for line in output.splitlines() if line.strip()]
    starts = [e for e in events if e["type"] == "thread.started"]
    turns = [e for e in events if e["type"] == "turn.completed"]
    check(len(starts) == len(turns) == 1 and events[-1] == turns[0]
          and not any(e["type"] in ("error", "turn.failed") for e in events), "Codex 回执缺失、失败或多轮混入")
    messages = [e["item"] for e in events if e["type"] == "item.completed"
                and e["item"]["type"] == "agent_message" and e["item"].get("phase") in (None, "final_answer")]
    return starts[0].get("thread_id"), messages[-1].get("text") if messages else None, turns[0].get("usage")


def save(path, data):
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False) + "\n", encoding="utf-8")
    tmp.replace(path)


def run(args, path):
    check(args.turn > 0 and args.prompt, "轮次从 1 开始，需提供本轮任务或 - 读取标准输入")
    prompt = sys.stdin.read() if args.prompt == "-" else args.prompt
    check(prompt.strip(), "空任务")
    check(not args.write or (args.to == "codex" and args.write.strip()), "仅 Codex 隔离写可指定非空范围")
    check(not args.agy_mode or args.to == "agy", "--agy-mode 只适用于 agy")
    job = dict(task=args.task, to=args.to, write=args.write, **workspace(args.write, path.resolve()))
    prev = {}
    if args.turn > 1:
        prev = json.loads((path / f"{args.turn - 1}.json").read_text(encoding="utf-8"))
        check(prev.get("status") == "answered" and prev.get("turn") == args.turn - 1,
              "前轮结果不明，先核实进程、回执和产物，勿重发")
        check(all(prev[k] == v for k, v in job.items()), "任务、方向、目录、基线或写入范围变化，停止续接")
        job["id"] = valid_id(prev.get("id"))
        latest = json.loads((path / "latest.json").read_text(encoding="utf-8"))
        check((latest.get("id"), latest.get("turn")) == (job["id"], args.turn - 1),
              "最近答复与前轮 ID 或轮次不一致，停止续接")
    if args.to == "agy":
        # Older receipts predate this field and always used --mode plan --sandbox.
        mode = prev.get("agy_mode", "plan") if prev else args.agy_mode or "normal"
        check(mode in ("normal", "plan") and (not args.agy_mode or args.agy_mode == mode),
              "agy 调用方式未知或与前轮不一致，停止续接")
        job["agy_mode"] = mode
    job.update(turn=args.turn, model=args.model or prev.get("model"), effort=args.effort or prev.get("effort"))
    check(job["model"] and bool(job["effort"]) == (args.to == "codex"),
          "首轮指定 --model，仅 Codex 同时指定 --effort")
    argv, stdin = command(job, prompt)
    path.mkdir(parents=True, exist_ok=True, mode=0o700)
    receipt = path / f"{args.turn}.json"
    # Reserve before launch. A crash leaves the slot occupied, never a silent retry.
    with receipt.open("x", encoding="utf-8") as stream:
        json.dump(dict(job, status="pending", pid=os.getpid()), stream, ensure_ascii=False)
    start = time.monotonic()
    out, err = receipt.with_suffix(".stdout"), receipt.with_suffix(".stderr")
    # Keep partial events recoverable even if the caller stops waiting mid-turn.
    with out.open("xb") as stdout, err.open("xb") as stderr:
        child = subprocess.Popen(argv, stdin=subprocess.PIPE if stdin else subprocess.DEVNULL,
                                 stdout=stdout, stderr=stderr, cwd=job["cwd"])
        save(receipt, dict(job, status="pending", pid=os.getpid(), child=child.pid))
        child.communicate(stdin.encode("utf-8") if stdin else None)
    job.update(seconds=round(time.monotonic() - start, 2), exit=child.returncode, status="unconfirmed")
    try:
        check(child.returncode == 0, "CLI 调用失败")
        output = out.read_text(encoding="utf-8")
        sid, answer, usage = parse(args.to, output, err.read_text(encoding="utf-8", errors="replace"))
        valid_id(sid)
        check(job.get("id", sid) == sid, "回执 ID 与原任务不符")
        check(isinstance(answer, str) and answer.strip(), "结果正文为空")
        # If the controller stopped waiting, it can still retrieve the last reply.
        save(path / "latest.json", dict(id=sid, turn=args.turn, answer=answer))
        job.update(id=sid, status="answered", usage=usage)
    finally:
        save(receipt, job)
        if job["status"] != "answered":
            print(f"保留现场，核查 {out} 与 {err}", file=sys.stderr)
    print(json.dumps(job, ensure_ascii=False))
    print(answer.strip(), flush=True)
    out.unlink()
    err.unlink()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("to", choices=["codex", "agy", "show"])
    parser.add_argument("task", nargs="?", help="本机唯一的短任务名，show 省略时只列当前目录的任务")
    parser.add_argument("turn", type=int, nargs="?")
    parser.add_argument("--model")
    parser.add_argument("--effort")
    parser.add_argument("--agy-mode", choices=("normal", "plan"),
                        help="agy 新任务默认沿用 CLI 设置，盲审选 plan 加终端沙箱。续接自动沿用前轮")
    parser.add_argument("--write", default="", help="仅限已核实隔离写，每轮重申范围")
    parser.add_argument("--prompt", "-p", help="本轮增量，- 表示从 stdin 读取")
    args = parser.parse_args()
    home = Path(os.getenv("GANCAO_SKILLS_HOME") or Path.home() / ".gancao-skills")
    check(home.is_absolute(), "运行目录必须为绝对路径")
    state = home / "codex-agy-collab" / "state"
    if args.to == "show" and not args.task:
        for first in sorted(state.glob("*/1.json")):
            try:
                if json.loads(first.read_text(encoding="utf-8")).get("cwd") == str(Path.cwd().resolve()):
                    print(first.parent.name)
            except (OSError, ValueError, AttributeError):
                print(f"回执不可读，跳过 {first.parent.name}", file=sys.stderr)
        return
    check(args.task and re.fullmatch(r"[\w-]{1,80}", args.task), "任务名只用字母、数字、中文、下划线和短横线")
    path = state / args.task
    if args.to == "show":
        print(path)
        files = sorted(path.glob("[0-9]*.json"), key=lambda f: int(f.stem))
        check(files, "未找到任务")
        for f in files:
            print(f.read_text(encoding="utf-8").strip() or "未完成，勿重发")
    else:
        check(args.turn is not None, "必须指定轮次")
        run(args, path)


if __name__ == "__main__":
    try:
        main()
    except FileExistsError:
        sys.exit("本轮已占用，先用 show 核实，不重复派工")
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as error:
        sys.exit(f"停止派工，请核实原任务与回执。{error}")
