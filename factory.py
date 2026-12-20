#!/usr/bin/env python3
"""Local workflow for small games."""
import argparse
import json
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent
STAGES = ("idea", "design", "prototype", "quality", "playtest", "decision")
ARTIFACTS = ("brief", "design", "prototype", "quality", "playtest", "decision")


def read_state(project):
    path = project / "factory.json"
    if not path.is_file():
        raise ValueError(f"Не найден проект Game Factory: {path}")
    try:
        state = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError(f"Не удалось прочитать {path}: {exc}") from exc
    if not isinstance(state, dict) or state.get("stage") not in STAGES or not isinstance(state.get("name"), str) or not isinstance(state.get("history"), list):
        raise ValueError(f"Некорректное состояние проекта: {path}")
    return state


def write_state(project, state):
    (project / "factory.json").write_text(json.dumps(state, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def initialize(project, name, *, quiet=False):
    if not name.strip():
        raise ValueError("Название не может быть пустым")
    if project.exists() and (not project.is_dir() or any(project.iterdir())):
        raise ValueError(f"Папка уже существует и не пуста: {project}")
    project.mkdir(parents=True, exist_ok=True)
    for artifact in ARTIFACTS:
        template = (ROOT / "factory" / "templates" / f"{artifact}.md").read_text(encoding="utf-8")
        (project / f"{artifact}.md").write_text(template.replace("{name}", name.strip()), encoding="utf-8")
    write_state(project, {"name": name.strip(), "stage": STAGES[0], "history": []})
    if not quiet:
        print(f"Создан проект: {project.resolve()}")


def show_status(project):
    state = read_state(project)
    index = STAGES.index(state["stage"])
    print(f"Игра: {state['name']}\nЭтап: {state['stage']} ({index + 1}/{len(STAGES)})")
    print(f"Текущий артефакт: {project / (ARTIFACTS[index] + '.md')}")
    if state["history"]:
        last = state["history"][-1]
        print(f"Последний переход: {last.get('from', '?')} → {last.get('to', '?')}: {last.get('evidence', '')}")


def format_prompt(project):
    state = read_state(project)
    index = STAGES.index(state["stage"])
    role = (ROOT / "factory" / "roles" / f"{state['stage']}.md").read_text(encoding="utf-8").strip()
    lines = [f"Игра: {state['name']}\nПроект: {project.resolve()}\nЭтап: {state['stage']}\n", role,
             f"\nНачните с файла: {(project / (ARTIFACTS[index] + '.md')).resolve()}"]
    if index:
        lines.append(f"Для контекста при необходимости: {(project / (ARTIFACTS[index - 1] + '.md')).resolve()}")
    lines.append("Читайте только необходимое; сообщите результат, проверки и следующий шаг.")
    return '\n'.join(lines)


def prompt(project):
    print(format_prompt(project))


def advance(project, evidence, *, quiet=False):
    state = read_state(project)
    evidence = evidence.strip()
    if not evidence:
        raise ValueError("Укажите сведения о выполненной работе через --evidence")
    index = STAGES.index(state["stage"])
    if index == len(STAGES) - 1:
        raise ValueError("Это последний этап; запишите решение в decision.md")
    artifact = project / (ARTIFACTS[index] + ".md")
    if not artifact.is_file() or not artifact.read_text(encoding="utf-8").strip():
        raise ValueError(f"Отсутствует артефакт этапа: {artifact}")
    old, new = state["stage"], STAGES[index + 1]
    state["history"].append({"from": old, "to": new, "evidence": evidence, "at": datetime.now(timezone.utc).isoformat(timespec="seconds")})
    state["stage"] = new
    write_state(project, state)
    if not quiet:
        print(f"{old} → {new}. Свидетельство записано; его достоверность не проверена автоматически.")


def main():
    parser = argparse.ArgumentParser(description="Game Factory: локальный процесс разработки игр")
    sub = parser.add_subparsers(dest="command", required=True)
    init = sub.add_parser("init", help="создать карточку игры")
    init.add_argument("project", type=Path)
    init.add_argument("--name", required=True)
    for command in ("status", "prompt", "advance"):
        item = sub.add_parser(command)
        item.add_argument("project", type=Path)
        if command == "advance":
            item.add_argument("--evidence", required=True)
    args = parser.parse_args()
    try:
        if args.command == "init": initialize(args.project, args.name)
        elif args.command == "status": show_status(args.project)
        elif args.command == "prompt": prompt(args.project)
        else: advance(args.project, args.evidence)
    except (ValueError, OSError) as exc:
        parser.exit(2, f"Ошибка: {exc}\n")


if __name__ == "__main__":
    main()
