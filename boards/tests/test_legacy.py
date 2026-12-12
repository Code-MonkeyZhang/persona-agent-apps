"""Moving the three local boards in from their old files and back out."""

import json
from pathlib import Path

import pytest

from boards import legacy
from boards.db import Store
from boards.legacy import export_main, import_main
from boards.service import BoardService

from support import legacy_package


@pytest.fixture
def package():
    return legacy_package()


def test_import_copies_every_board_once(store, package):
    added = legacy.import_package(store, package, {"articles_root": "/articles", "study_root": "/study"})
    assert added == {"input": 3, "output": 2, "study": 3}
    assert legacy.import_package(store, package) == {"input": 0, "output": 0, "study": 0}
    cards = {card["id"]: card for card in store.cards("input")}
    assert cards["2"]["createdAt"] == "2026-02-05T02:47:24.424Z" and cards["2"]["doneAt"] == "2026-03-05T02:47:24.424Z"
    assert cards["2"]["body"] == "看过一半" and cards["2"]["source"] == "imported" and cards["2"]["agentId"] is None
    assert cards["2"]["fields"] == {"type": "播客", "topic": "行业", "priority": "P0", "url": "https://www.youtube.com/watch?v=2", "link": "收集/专访.md"}


def test_import_keeps_the_values_the_board_knows_and_drops_the_rest(store, package):
    legacy.import_package(store, package)
    odd = store.card("input", "3")
    assert (odd["status"], odd["title"]) == ("存货", "旧形式")
    assert odd["fields"] == {"type": None, "topic": None, "priority": None, "url": None, "link": None}
    # The old file had no time for this card, so it got the time of the import.
    assert odd["createdAt"] is not None and odd["doneAt"] is None
    assert store.card("output", "2")["status"] is None
    section = store.card("study", "javascript/3")
    assert (section["status"], section["fields"]["value"], section["fields"]["code"]) == ("学习中", None, None)
    assert section["fields"]["optional"] is True and section["fields"]["lectures"] == 4


def test_import_moves_the_counters_past_the_largest_id(store, package):
    legacy.import_package(store, package)
    service = BoardService(store)
    assert service.tool_add({"board": "input", "title": "新的"}).change["ids"] == ["4"]
    assert service.tool_add({"board": "output", "title": "新的"}).change["ids"] == ["3"]


def test_import_keeps_the_courses_in_order_and_what_they_carry(store, package):
    legacy.import_package(store, package)
    courses = store.courses()
    assert [course["id"] for course in courses] == ["react", "javascript"]
    assert courses[0]["data"]["material"] == "framework/React" and courses[0]["data"]["codeRoot"] == "ultimate-react-course"
    assert [card["id"] for card in store.cards("study")] == ["react/1", "react/12", "javascript/3"]
    assert store.card("study", "react/12")["body"] == "重点" and store.card("study", "react/12")["fields"]["target"] == "App.tsx"


def test_a_course_that_a_later_import_does_not_list_stays(store, package):
    legacy.import_package(store, package)
    trimmed = {"version": 5, "courses": [package["study"]["courses"][0]]}
    assert legacy.import_study(store, trimmed) == 0
    assert [course["id"] for course in store.courses()] == ["react", "javascript"]


def test_roots_are_stored_only_while_the_settings_have_none(store, package):
    legacy.import_package(store, package, {"articles_root": "/first", "study_root": "/study"})
    legacy.import_package(store, package, {"articles_root": "/second"})
    assert store.get_setting("articles_root") == "/first" and store.get_setting("study_root") == "/study"
    assert store.get_setting("articles_root") == "/first"


def _without_time(document):
    return {key: value for key, value in document.items() if key != "savedAt"}


def test_export_round_trips_into_the_old_shapes(store, package):
    legacy.import_package(store, package)
    exported = legacy.export_package(store)
    assert _without_time(exported["output"]) == package["output"]
    assert _without_time(exported["study"]) == package["study"]
    # The odd values of the third card are the only thing an import changes.
    assert exported["input"]["items"][:2] == package["input"]["items"][:2]
    assert exported["input"]["items"][2] == {
        **package["input"]["items"][2], "type": None, "topic": None, "priority": None, "status": "存货",
        "createdAt": store.card("input", "3")["createdAt"],
    }
    assert exported["input"]["nextId"] == 4 and exported["input"]["version"] == 3


def test_export_carries_what_was_added_since_the_import(store, package):
    legacy.import_package(store, package)
    service = BoardService(store)
    service.tool_add({"board": "input", "title": "新的", "type": "博客", "url": "https://example.com/new"})
    service.tool_add({"board": "study", "title": "New chapter", "course": "React"})
    service.tool_move({"board": "input", "ids": ["输入#1"], "status": "已消费"})
    exported = legacy.export_package(store)
    assert exported["input"]["nextId"] == 5
    assert exported["input"]["items"][-1]["type"] == "博客" and exported["input"]["items"][-1]["id"] == "4"
    assert exported["input"]["items"][0]["status"] == "已消费" and exported["input"]["items"][0]["consumedAt"] is not None
    assert exported["study"]["courses"][0]["sections"][-1] == {
        "id": 13, "title": "New chapter", "optional": False, "lectures": None, "minutes": None, "status": "未开始",
        "value": None, "target": None, "note": "", "code": None, "doneAt": None,
    }
    # What came out goes back in unchanged.
    other = Store(store.path.with_name("other.db"))
    try:
        assert legacy.import_package(other, exported) == {"input": 4, "output": 2, "study": 4}
        again = legacy.export_package(other)
        assert _without_time(again["input"]) == _without_time(exported["input"])
        assert _without_time(again["output"]) == _without_time(exported["output"])
        assert _without_time(again["study"]) == _without_time(exported["study"])
    finally:
        other.close()


def _write(tmp_path, package):
    (tmp_path / "articles" / "市场" / "宣传看板").mkdir(parents=True)
    (tmp_path / "articles" / "消费看板").mkdir()
    # Each data.json sits inside the folder of its old board, as it does on disk.
    (tmp_path / "study" / "study-board").mkdir(parents=True)
    paths = {
        "input": tmp_path / "articles" / "消费看板" / "data.json",
        "output": tmp_path / "articles" / "市场" / "宣传看板" / "data.json",
        "study": tmp_path / "study" / "study-board" / "data.json",
    }
    for key, path in paths.items():
        path.write_text(json.dumps(package[key], ensure_ascii=False), encoding="utf-8")
    return paths


def test_the_command_line_imports_three_files_and_finds_their_roots(tmp_path, package, monkeypatch, capsys):
    monkeypatch.setattr(legacy, "DB_PATH", tmp_path / "data" / "boards.db")
    paths = _write(tmp_path, package)
    assert import_main([str(paths["input"]), str(paths["output"]), str(paths["study"])]) == 0
    assert "内容输入 3 条，内容输出 2 条，学习 3 章" in capsys.readouterr().out
    store = Store(tmp_path / "data" / "boards.db")
    try:
        # The relative paths of both roots are written against the folder above the old board.
        assert store.get_setting("articles_root") == str(tmp_path / "articles")
        assert store.get_setting("study_root") == str(tmp_path / "study")
        assert len(store.cards("input")) == 3
    finally:
        store.close()
    # Running it again adds nothing.
    assert import_main([str(paths["input"]), str(paths["output"]), str(paths["study"])]) == 0
    assert "内容输入 0 条" in capsys.readouterr().out


def test_the_command_line_skips_a_file_it_is_not_given(tmp_path, package, monkeypatch):
    monkeypatch.setattr(legacy, "DB_PATH", tmp_path / "boards.db")
    paths = _write(tmp_path, package)
    assert import_main(["-", str(paths["output"]), "-"]) == 0
    store = Store(tmp_path / "boards.db")
    try:
        assert len(store.cards("output")) == 2 and store.cards("input") == [] and store.cards("study") == []
        assert store.get_setting("articles_root") is None and store.get_setting("study_root") is None
    finally:
        store.close()


def test_the_command_line_takes_roots_from_flags_and_a_package_from_one_file(tmp_path, package, monkeypatch):
    monkeypatch.setattr(legacy, "DB_PATH", tmp_path / "boards.db")
    paths = _write(tmp_path, package)
    import_main([str(paths["input"]), "-", "-", "--articles-root", "/elsewhere"])
    store = Store(tmp_path / "boards.db")
    try:
        assert store.get_setting("articles_root") == str(Path("/elsewhere").resolve())
        package_file = tmp_path / "backup.json"
        assert export_main([str(package_file)]) == 0
        assert json.loads(package_file.read_text(encoding="utf-8"))["input"]["items"][0]["title"] == "年终总结"
    finally:
        store.close()
    monkeypatch.setattr(legacy, "DB_PATH", tmp_path / "fresh.db")
    assert import_main([str(package_file)]) == 0
    fresh = Store(tmp_path / "fresh.db")
    try:
        assert len(fresh.cards("input")) == 3 and fresh.get_setting("articles_root") is None
    finally:
        fresh.close()


def test_the_command_line_refuses_a_shape_it_cannot_read(tmp_path, monkeypatch):
    monkeypatch.setattr(legacy, "DB_PATH", tmp_path / "boards.db")
    with pytest.raises(SystemExit):
        import_main(["a.json", "b.json"])
    with pytest.raises(SystemExit, match="读不了"):
        import_main([str(tmp_path / "missing.json")])
