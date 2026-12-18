"""Validation, numbering, queries and the GitHub mirror of the board service."""

import json

import pytest

from boards import catalog
from boards.db import CardNotFound
from boards.service import SYNC_TTL_SECONDS, BoardError

from support import issue, VIDEO, VIDEO_TITLE

FIRST = "2026-01-05T02:47:24.424Z"


def _add(service, board="input", **overrides):
    args = {"board": board, "title": "黄仁勋专访", "type": "播客", "topic": "行业", "priority": "P0",
            "url": "https://www.youtube.com/watch?v=1"}
    args.update(overrides)
    return service.tool_add(args)


# --- Definitions ----------------------------------------------------------------


def test_definitions_follow_the_catalog(service):
    empty = service.definitions()
    assert list(empty) == ["task", "study", "input", "output"]
    assert [status.name for status in empty["input"].statuses] == ["存货", "准备消费", "在消费中", "已消费"]
    assert [(status.name, status.side) for status in empty["output"].statuses][0] == (None, True)
    # Before the first sync the task board shows the Status options it already knows.
    assert [status.name for status in empty["task"].statuses] == [None, "Backlog", "Ready", "In progress", "In review", "Done"]
    assert [option.value for option in empty["study"].field("course").options] == []


def test_definitions_take_their_options_from_the_tables(local):
    definitions = local.definitions()
    assert [(option.value, option.label) for option in definitions["study"].field("course").options] == [
        ("react", "React"), ("javascript", "JavaScript"),
    ]
    assert definitions["input"].field("topic").none_label == "未分"
    assert definitions["output"].terminal == "已发布" and definitions["task"].terminal is None
    assert definitions["study"].color_field == "course" and definitions["output"].color_field is None


def test_a_board_is_found_by_key_or_by_name_and_another_name_is_an_error(service):
    assert service.definition("task").key == "task"
    assert service.definition("内容输入").key == "input"
    assert service.definition(" Study ").key == "study"
    for unknown in ("消息", "", None, "boards"):
        with pytest.raises(BoardError, match="没有名为|缺少看板"):
            service.definition(unknown)


def test_bootstrap_lists_the_boards_in_tab_order(service, github):
    github.failure = "连不上 GitHub"
    service.store.set_setting("github_token", "ghp_x")
    bootstrap = service.bootstrap()
    assert [board["key"] for board in bootstrap["boards"]] == ["task", "study", "input", "output"]
    assert bootstrap["boards"][2]["colorField"] == "type"
    assert bootstrap["boards"][3]["statuses"][0] == {"name": None, "label": "无状态", "color": "#d4d4d8", "side": True}
    assert bootstrap["task"] == {"configured": True, "syncedAt": None, "stale": False, "owner": "Code-MonkeyZhang", "project": 6}


def test_a_neighbor_is_one_step_along_the_mainline():
    assert catalog.OUTPUT.neighbor("想法", 1).name == "写作中"
    assert catalog.OUTPUT.neighbor("已发布", 1) is None
    assert catalog.OUTPUT.neighbor("想法", -1) is None
    # A side status is not on the line, so a card on it has no neighbor.
    assert catalog.OUTPUT.neighbor(None, 1) is None
    assert catalog.STUDY.neighbor("已完成", 1) is None and catalog.STUDY.neighbor("已完成", -1).name == "学习中"


# --- Codes and references ------------------------------------------------------


@pytest.mark.parametrize("reference", ["输入#1", "1", "#1", " input#1 ", 1])
def test_a_numbered_card_is_found_by_its_code_or_by_its_number(service, reference):
    _add(service)
    card, problem = service._locate(catalog.INPUT, reference)
    assert problem is None and card["id"] == "1" and service.code(catalog.INPUT, card) == "输入#1"


def test_a_code_of_another_board_is_refused(service):
    _add(service)
    card, problem = service._locate(catalog.INPUT, "输出#1")
    assert card is None and problem == "编号 输出#1 不是看板内容输入的"
    _add(service, title="另一条", url="https://example.com/2")
    result = service.tool_update({"board": "output", "id": "输入#1"})
    assert result.text == "编号 输入#1 不是看板内容输出的。请先用 board_query 查询，并使用返回里每条前面的 [编号]。"
    assert service._locate(catalog.INPUT, "abc")[1] == "看板内容输入的编号无法识别，形如 输入#90"


@pytest.mark.parametrize("reference", ["react#S12", "react/12", "REACT#12", "react # s12"])
def test_a_section_is_found_by_course_and_number(local, reference):
    card, problem = local._locate(local.definition("study"), reference)
    assert problem is None and card["id"] == "react/12" and local.code(local.definition("study"), card) == "react#S12"


def test_a_section_needs_its_course(local):
    assert local._locate(local.definition("study"), "12")[1] == "看板学习的编号无法识别，要带课程 id，形如 react#S12"
    assert local._locate(local.definition("study"), "react#S1")[0]["title"] == "Welcome"


# --- Adding --------------------------------------------------------------------


def test_add_posts_at_once_with_the_conversation_that_made_it(service):
    result = _add(service, agentId="agent-1", sessionId="session-1")
    assert result.text == "已加入 [输入#1] 黄仁勋专访，存货，播客，行业，P0"
    assert result.outcome == "completed"
    assert result.change == {"action": "create", "board": "input", "ids": ["1"]}
    card = service.store.card("input", "1")
    assert card["status"] == "存货" and card["source"] == "agent"
    assert (card["agentId"], card["sessionId"]) == ("agent-1", "session-1")
    assert card["fields"]["url"] == "https://www.youtube.com/watch?v=1" and card["doneAt"] is None


def test_add_asks_for_a_title_instead_of_guessing_one(service):
    result = service.tool_add({"board": "output", "title": "  "})
    assert result.outcome == "clarified" and result.text.startswith("缺少标题")
    assert result.change is None and service.store.cards("output") == []


def test_add_leaves_what_it_cannot_judge_unset(service):
    result = service.tool_add({"board": "input", "title": "只有标题", "type": "未定"})
    assert result.outcome == "completed" and result.text == "已加入 [输入#1] 只有标题，存货"
    assert service.store.card("input", "1")["fields"] == {
        "type": None, "topic": None, "priority": None, "url": None, "link": None,
    }


def test_a_link_alone_names_its_card_from_its_page(service, titles):
    result = service.tool_add({"board": "input", "url": VIDEO, "type": "播客", "agentId": "agent-1", "sessionId": "session-1"})
    assert result.outcome == "completed" and result.text == f"已加入 [输入#1] {VIDEO_TITLE}，存货，播客"
    assert result.change == {"action": "create", "board": "input", "ids": ["1"]}
    assert titles.calls == [VIDEO]
    # The conversation that made the call is kept, as on any other card.
    card = service.store.card("input", "1")
    assert (card["title"], card["agentId"], card["sessionId"]) == (VIDEO_TITLE, "agent-1", "session-1")


def test_a_link_whose_page_does_not_name_itself_asks_for_the_title(service, titles):
    titles.failure = "网站返回了 HTTP 403"
    result = service.tool_add({"board": "input", "url": "https://example.com/1", "type": "文章"})
    assert result.outcome == "clarified" and result.text.startswith("没能从这个链接读到标题，暂未加入")
    assert result.change is None and service.store.cards("input") == []


def test_a_title_is_read_only_for_the_input_board_and_only_when_it_is_missing(service, local, titles):
    _add(service)
    assert service.tool_add({"board": "output", "url": "https://example.com/1"}).outcome == "clarified"
    assert service.tool_add({"board": "study", "url": "https://example.com/1"}).outcome == "clarified"
    assert local.tool_add({"board": "study", "title": "New chapter", "course": "React"}).outcome == "completed"
    # A link that is already on the board is answered before its page is read.
    again = service.tool_add({"board": "input", "url": VIDEO})
    assert again.outcome == "no_action" and titles.calls == []


def test_an_invalid_link_without_a_title_fails_before_anything_is_read(service, titles):
    result = service.tool_add({"board": "input", "url": "javascript:alert(1)"})
    assert (result.outcome, result.text) == ("failed", "没有加入：链接不是有效的 http 或 https 地址：javascript:alert(1)")
    assert titles.calls == []


def test_the_title_of_a_card_is_read_again_from_its_link(local, titles):
    titles.answers["https://www.youtube.com/watch?v=2"] = "黄仁勋专访"
    card = local.fetch_title("input", "2")
    assert card["title"] == "黄仁勋专访" and local.store.card("input", "2")["title"] == "黄仁勋专访"
    # Everything else on the card stays as it was.
    assert card["fields"]["link"] == "收集/专访.md" and card["body"] == "看过一半" and card["status"] == "已消费"
    # A page that names the card as it is already named changes nothing.
    before = local.store.card("input", "2")
    assert local.fetch_title("input", "2") == card and local.store.card("input", "2") == before
    assert titles.calls == ["https://www.youtube.com/watch?v=2"] * 2


def test_a_title_that_cannot_be_read_changes_nothing_and_says_why(local, titles):
    titles.failure = "连不上这个链接：timed out"
    before = local.store.card("input", "2")
    with pytest.raises(BoardError, match="没能从链接读到标题：连不上这个链接：timed out"):
        local.fetch_title("input", "2")
    assert local.store.card("input", "2") == before


def test_a_card_without_a_link_and_the_mirror_have_no_title_to_read(local, synced):
    with pytest.raises(BoardError, match="这张卡片没有内容地址"):
        local.fetch_title("input", "3")
    with pytest.raises(CardNotFound):
        local.fetch_title("input", "99")
    with pytest.raises(BoardError, match="看板任务的标题在 GitHub 上改"):
        synced.fetch_title("task", "desktop/32")


def test_add_puts_a_new_card_at_the_start_of_the_line_of_its_board(service, local):
    assert service.tool_add({"board": "output", "title": "想法", "difficulty": "Easy"}).text == "已加入 [输出#1] 想法，想法，Easy"
    added = local.tool_add({"board": "study", "title": "New chapter", "course": "React"})
    assert added.text == "已加入 [react#S13] New chapter，未开始" and added.change["ids"] == ["react/13"]
    assert local.tool_add({"board": "study", "title": "Another", "course": "javascript"}).text == "已加入 [javascript#S04] Another，未开始"


def test_add_without_a_course_fails_on_the_study_board(local):
    result = local.tool_add({"board": "study", "title": "New chapter"})
    assert (result.outcome, result.text) == ("failed", "没有加入：请选择课程")


def test_the_task_board_takes_no_new_card(synced):
    assert synced.tool_add({"board": "task", "title": "x"}).text == "没有加入：看板任务是 GitHub Project 的镜像，卡片在 GitHub 上增删"


def test_the_task_board_loses_no_card(synced):
    result = synced.tool_delete({"board": "task", "id": "桌面#154"})
    assert (result.outcome, result.text) == ("failed", "没有删除：看板任务是 GitHub Project 的镜像，卡片在 GitHub 上增删")
    assert len(synced.store.cards("task")) == 4


@pytest.mark.parametrize("board, overrides, message", [
    ("input", {"type": "杂志"}, "看板内容输入的形式没有「杂志」这个选项，可选：视频、播客、文章、博客、论文"),
    ("input", {"topic": "火星"}, "看板内容输入的领域没有「火星」这个选项，可选：技术、行业、商业、人文、娱乐"),
    ("input", {"priority": "P9"}, "看板内容输入的优先级没有「P9」这个选项，可选：P0、P1、P2、P3"),
    ("input", {"url": "javascript:alert(1)"}, "链接不是有效的 http 或 https 地址：javascript:alert(1)"),
    ("input", {"url": "example.com/x"}, "链接不是有效的 http 或 https 地址：example.com/x"),
    ("input", {"difficulty": "Easy"}, "看板内容输入没有 difficulty 这个字段"),
    ("output", {"type": "视频"}, "看板内容输出没有 type 这个字段"),
    ("output", {"priority": "P4"}, "看板内容输出的优先级没有「P4」这个选项，可选：P0、P1、P2、P3"),
    ("output", {"difficulty": "高"}, "看板内容输出的难度没有「高」这个选项，可选：Hard、Med、Easy"),
])
def test_invalid_values_never_reach_a_board(service, board, overrides, message):
    result = service.tool_add({"board": board, "title": "x", **overrides})
    assert (result.outcome, result.text) == ("failed", f"没有加入：{message}")
    assert result.change is None and service.store.cards("input") == [] and service.store.cards("output") == []


def test_a_duplicate_link_is_not_added_twice(service):
    first = _add(service)
    again = _add(service, title="同一个视频", agentId="agent-2", sessionId="session-2")
    assert again.outcome == "no_action"
    assert again.text == ("看板里已经有这一条：[输入#1] 黄仁勋专访，没有重复加入。"
                          "用户确实要再加一条时带上 allow_duplicate=true 重新调用。")
    assert again.change is None and len(service.store.cards("input")) == 1
    forced = _add(service, title="同一个视频", allow_duplicate=True)
    assert forced.outcome == "completed" and forced.change["ids"] == ["2"]
    assert first.change["ids"] == ["1"]


def test_a_card_an_agent_added_moments_ago_is_not_added_twice(service):
    _add(service, url=None, title="  黄仁勋专访 ")
    again = _add(service, url=None, title="黄仁勋专访")
    assert again.outcome == "no_action" and "输入#1" in again.text
    # A card added from the panel does not count as one the Agent just added.
    service.store.update("input", "1", {"source": "manual"})
    assert _add(service, url=None, title="黄仁勋专访").outcome == "completed"


def test_the_panel_creates_a_card_and_ignores_keys_it_does_not_know(service):
    card = service.create("内容输入", {"title": "手动加的", "type": "文章", "nonsense": 1})
    assert card["code"] == "输入#1" and card["source"] == "manual"
    assert card["fields"] == {"type": "文章", "topic": None, "priority": None, "url": None, "link": None}
    with pytest.raises(BoardError, match="请输入标题"):
        service.create("input", {"title": " "})


# --- Moving --------------------------------------------------------------------


def test_move_stamps_the_time_of_the_last_status_and_clears_it_on_the_way_back(service):
    _add(service)
    moved = service.tool_move({"board": "input", "ids": ["输入#1"], "status": "已消费"})
    assert moved.text == "已把 1 张卡片移到「已消费」：[输入#1]。" and moved.outcome == "completed"
    assert moved.change == {"action": "move", "board": "input", "ids": ["1"]}
    assert service.store.card("input", "1")["doneAt"] is not None
    service.tool_move({"board": "input", "ids": ["输入#1"], "status": "在消费中"})
    assert service.store.card("input", "1")["doneAt"] is None
    # Staying in the last status does not stamp it again.
    service.store.update("input", "1", {"status": "已消费", "doneAt": FIRST})
    assert service.patch("input", "1", {"status": "已消费"})["doneAt"] == FIRST


def test_move_reaches_a_side_status_and_names_it(service):
    service.create("output", {"title": "想法"})
    assert service.tool_move({"board": "output", "ids": ["输出#1"], "status": "无状态"}).text == "已把 1 张卡片移到「无状态」：[输出#1]。"
    assert service.store.card("output", "1")["status"] is None
    assert service.tool_move({"board": "output", "ids": ["输出#1"], "status": "想法"}).text == "已把 1 张卡片移到「想法」：[输出#1]。"
    refused = service.tool_move({"board": "input", "ids": ["输入#1"], "status": "无状态"})
    assert refused.text == "没有移动：看板内容输入没有空状态，可用：存货、准备消费、在消费中、已消费"


def test_move_reports_what_went_unchanged_and_what_was_missing(service):
    _add(service)
    _add(service, title="第二条", url="https://example.com/2")
    result = service.tool_move({"board": "input", "ids": ["输入#1", "输入#999", 2], "status": "准备消费"})
    assert result.outcome == "completed"
    assert result.text == "已把 2 张卡片移到「准备消费」：[输入#1]、[输入#2]。没有移动：没有找到 输入#999。"
    again = service.tool_move({"board": "input", "ids": ["输入#1"], "status": "准备消费"})
    assert (again.outcome, again.text, again.change) == ("no_action", "已经在「准备消费」：[输入#1]。", None)


def test_move_rejects_what_it_cannot_read(service):
    _add(service)
    result = service.tool_move({"board": "input", "ids": ["输入#1"], "status": "完成"})
    assert (result.outcome, result.text) == ("failed", "没有移动：看板内容输入没有「完成」这个状态，可用：存货、准备消费、在消费中、已消费")
    for bad in (None, [], {}):
        assert service.tool_move({"board": "input", "ids": bad, "status": "已消费"}).text.startswith("ids 要填")


def test_a_status_name_is_folded_before_it_is_matched(service):
    service.create("output", {"title": "想法"})
    service.patch("output", "1", {"status": " 写作中 "})
    assert service.store.card("output", "1")["status"] == "写作中"


# --- Updating ------------------------------------------------------------------


def test_update_patches_only_the_given_fields(service):
    _add(service, body="原备注")
    result = service.tool_update({"board": "input", "id": "输入#1", "priority": "P1", "body": "新备注"})
    assert result.text == "已修改 [输入#1]：备注已更新，优先级 P0 → P1"
    assert result.outcome == "completed" and result.change == {"action": "update", "board": "input", "ids": ["1"]}
    card = service.store.card("input", "1")
    assert card["body"] == "新备注" and card["fields"]["type"] == "播客" and card["fields"]["topic"] == "行业"
    assert card["source"] == "agent" and card["status"] == "存货"


@pytest.mark.parametrize("empty", [None, "", "未定", "无"])
def test_update_clears_a_field_with_null_or_a_word_that_means_unset(service, empty):
    _add(service)
    service.tool_update({"board": "input", "id": "1", "priority": empty, "topic": empty, "type": empty})
    assert service.store.card("input", "1")["fields"] == {
        "type": None, "topic": None, "priority": None, "url": "https://www.youtube.com/watch?v=1", "link": None,
    }


def test_update_without_a_real_change_reports_no_action_and_writes_nothing(service):
    _add(service)
    before = service.store.card("input", "1")["updatedAt"]
    result = service.tool_update({"board": "input", "id": "1", "priority": "P0", "type": "播客", "title": "  "})
    assert (result.outcome, result.text, result.change) == ("no_action", "[输入#1] 这些字段与现有卡片相同，没有修改。", None)
    assert service.store.card("input", "1")["updatedAt"] == before


def test_update_rejects_a_foreign_field_and_a_locked_field(service, local):
    _add(service)
    assert service.tool_update({"board": "input", "id": "1", "value": "高"}).text == "没有修改：看板内容输入没有 value 这个字段"
    assert local.tool_update({"board": "study", "id": "react#S1", "course": "javascript"}).text == "没有修改：看板学习的课程不能在这里改"
    assert local.tool_update({"board": "study", "id": "react#S1", "lectures": -1}).text == "没有修改：讲数要是一个非负整数"


def test_update_fails_when_the_card_is_not_there(service):
    result = service.tool_update({"board": "input", "id": "输入#9"})
    assert (result.outcome, result.text) == ("failed", "没有找到 输入#9。请先用 board_query 查询，并使用返回里每条前面的 [编号]。")


def test_a_card_the_panel_patches_keeps_the_conversation_that_created_it(service):
    created = _add(service, agentId="agent-1", sessionId="session-1").change["ids"][0]
    service.patch("input", created, {"priority": "P2"})
    card = service.store.card("input", created)
    assert card["fields"]["priority"] == "P2" and (card["agentId"], card["sessionId"]) == ("agent-1", "session-1")


# --- Deleting ------------------------------------------------------------------


def test_delete_removes_the_card_at_once(service):
    _add(service)
    result = service.tool_delete({"board": "input", "id": "#1"})
    assert (result.text, result.outcome, result.change) == (
        "已删除 [输入#1] 黄仁勋专访。", "completed", {"action": "delete", "board": "input", "ids": ["1"]},
    )
    assert service.store.cards("input") == []
    assert service.tool_delete({"board": "input", "id": "1"}).outcome == "failed"
    with pytest.raises(CardNotFound):
        service.remove("input", "1")


# --- Queries -------------------------------------------------------------------


def test_query_filters_by_status_tag_priority_and_keyword(local):
    text = local.tool_query({"board": "input", "status": "存货"})
    assert text.splitlines() == [
        "内容输入（input）共 2 条：",
        "[输入#1] 年终总结（存货，文章，人文，P2）",
        "[输入#3] 旧形式（存货）",
        text.splitlines()[-1],
    ]
    assert text.splitlines()[-1].startswith("当前时间：")
    assert local.tool_query({"board": "input", "priority": "P9"}).startswith("内容输入（input）：没有符合条件的卡片。\n当前时间：")
    # A priority is matched without regard to case.
    assert local.tool_query({"board": "input", "priority": "p0"}).startswith("内容输入（input）共 1 条：")
    local.tool_move({"board": "input", "ids": ["输入#2"], "status": "在消费中"})
    assert local.tool_query({"board": "input", "priority": "P0"}).splitlines()[1] == "[输入#2] 黄仁勋专访（在消费中，播客，行业，P0）"
    only = local.tool_query({"board": "input", "tag": "行业"})
    assert "[输入#2]" in only and "[输入#1]" not in only
    assert local.tool_query({"board": "input", "keyword": "看过一半"}).splitlines()[1].startswith("[输入#2]")
    assert local.tool_query({"board": "input", "keyword": "没有这个词"}).startswith("内容输入（input）：没有符合条件的卡片。\n当前时间：")


def test_query_finds_the_cards_that_still_need_triage(local):
    untagged = local.tool_query({"board": "output", "tag": "未定"})
    assert untagged.splitlines()[:2] == ["内容输出（output）共 1 条：", "[输出#2] 没状态（无状态）"]
    unset_priority = local.tool_query({"board": "output", "priority": "未定"})
    assert "[输出#2]" in unset_priority and "[输出#1]" not in unset_priority


def test_query_matches_a_tag_by_its_label_or_its_value(local):
    for tag in ("React", "react", "高", "低"):
        assert local.tool_query({"board": "study", "tag": tag}).startswith("学习（study）共")
    # React alone does not pull in the sections of another course.
    assert "javascript" not in local.tool_query({"board": "study", "tag": "React"})


def test_query_spans_every_board_and_shares_the_limit(local):
    for board in ("input", "output", "study"):
        local.create(board, {"title": f"alpha {board}", **({"course": "react"} if board == "study" else {})})
    text = local.tool_query({"keyword": "alpha", "limit": 4})
    lines = text.splitlines()
    assert lines[0] == "任务（task）：没有符合条件的卡片。" and lines[-1].startswith("当前时间：")
    assert [line.split("]")[0] for line in lines if line.startswith("[")] == ["[react#S13", "[输入#4", "[输出#3"]
    assert "显示前" not in text


def test_query_tells_how_many_lines_it_left_out(local):
    text = local.tool_query({"board": "input", "limit": 1})
    assert text.splitlines()[0] == "内容输入（input）共 3 条，显示前 1 条："


def test_query_names_the_statuses_when_it_cannot_understand_one(local):
    assert local.tool_query({"board": "input", "status": "完成"}) == "看板内容输入没有「完成」这个状态，可用：存货、准备消费、在消费中、已消费"
    # Across several boards a status only applies where it exists.
    assert local.tool_query({"status": "想法"}).startswith("内容输出（output）共 1 条：")


def test_query_on_a_board_that_does_not_exist_says_so(service):
    assert service.tool_query({"board": "消息"}) == "没有名为「消息」的看板，可用：task 任务、study 学习、input 内容输入、output 内容输出"


def test_list_names_every_board_with_its_counts_and_what_is_unset(local):
    text = local.tool_list({})
    lines = text.splitlines()
    assert lines[0] == "四个看板："
    assert lines[1] == ("任务（task）：无 Status 0，Backlog 0，Ready 0，In progress 0，In review 0，Done 0。"
                        "编号是仓库名加 issue 号，形如 桌面#154、移动#43。")
    assert lines[2] == ("学习（study）：未开始 1，准备学习 0，学习中 1，已完成 1，已跳过 0。"
                        "编号是课程 id 加章节号，形如 react#S12。其中对项目价值未定 1。")
    assert lines[3] == ("内容输入（input）：存货 2，准备消费 0，在消费中 0，已消费 1。"
                        "编号形如 输入#90。其中形式未定 1，领域未定 1，优先级未定 1。")
    assert lines[4] == ("内容输出（output）：无状态 1，想法 1，写作中 0，待发布 0，已发布 0。"
                        "编号形如 输出#90。其中难度未定 1，优先级未定 1。")
    assert lines[5] == "任务看板还没有录入 GitHub Token，读不到 GitHub 上的数据。" and lines[-1].startswith("当前时间：")


# --- Order ---------------------------------------------------------------------


def test_cards_go_by_priority_then_age_and_a_finished_card_by_when_it_finished(local):
    stamps = {"4": "2026-01-01T00:00:00.000Z", "5": "2026-05-01T00:00:00.000Z", "6": "2026-03-01T00:00:00.000Z", "7": "2026-04-01T00:00:00.000Z"}
    for number, priority in zip(stamps, ["P2", None, "P0", "P2"]):
        local.create("input", {"title": f"card {number}", "priority": priority})
        local.store.update("input", number, {"createdAt": stamps[number]})
    # 1 is a P2 card from January. 3 and 5 have no priority and 3 is the newer of the two.
    assert [card["id"] for card in local.board_cards("input") if card["status"] == "存货"] == ["6", "7", "1", "4", "3", "5"]
    local.tool_move({"board": "input", "ids": ["输入#4"], "status": "已消费"})
    assert [card["id"] for card in local.board_cards("input") if card["status"] == "已消费"] == ["4", "2"]


def test_sections_follow_their_course_and_number(local):
    assert [card["code"] for card in local.board_cards("study")] == ["react#S01", "react#S12", "javascript#S03"]


def test_issues_go_by_priority_and_newest_first(synced):
    # Issues 154 share a date, so the one stored first stays first.
    assert [card["code"] for card in synced.board_cards("task")] == ["桌面#7", "桌面#154", "移动#154", "桌面#32"]


# --- The GitHub mirror ---------------------------------------------------------


def test_sync_replaces_the_mirror_with_the_open_issues(service, github):
    assert service.task_state()["configured"] is False
    with pytest.raises(BoardError, match="还没有录入 GitHub Token"):
        service.sync_tasks()
    service.store.set_setting("github_token", "ghp_test")
    result = service.sync_tasks()
    assert result == {"syncedAt": service.store.get_setting("task_synced_at"), "count": 4} and github.fetches == 1
    cards = {card["code"]: card for card in service.board_cards("task")}
    assert sorted(cards) == ["桌面#154", "桌面#32", "桌面#7", "移动#154"]
    card = cards["桌面#154"]
    assert card["title"] == "Issue 154" and card["status"] == "In progress" and card["source"] == "synced"
    assert card["fields"] == {
        "repo": "desktop", "number": 154, "itemId": "PVTI_persona-agent_154", "repoName": "persona-agent",
        "url": "https://github.com/Code-MonkeyZhang/persona-agent/issues/154", "labels": [],
        "difficulty": "Med", "priority": "P1", "state": "OPEN",
    }
    # A Status value that is no longer an option counts as none.
    assert cards["桌面#7"]["status"] is None
    assert [status.name for status in service.definition("task").statuses] == [None, "Backlog", "Ready", "In progress", "In review", "Done"]
    assert service.task_state() == {"configured": True, "syncedAt": result["syncedAt"], "stale": False,
                                    "owner": "Code-MonkeyZhang", "project": 6}


def test_task_statuses_and_extra_options_follow_github(service, github):
    github.project["fields"]["Status"]["order"] = ["Todo", "Doing"]
    github.project["fields"]["Status"]["options"] = {"Todo": "t1", "Doing": "d1"}
    github.project["fields"]["难度"]["order"] = ["Hard", "Med", "Easy", "Mid"]
    github.project["fields"]["难度"]["options"]["Mid"] = "d4"
    service.store.set_setting("github_token", "ghp_test")
    service.sync_tasks()
    task = service.definition("task")
    assert [status.name for status in task.statuses] == [None, "Todo", "Doing"]
    assert [option.value for option in task.field("difficulty").options] == ["Hard", "Med", "Easy", "Mid"]


def test_a_project_without_the_fields_is_refused(service, github):
    del github.project["fields"]["Priority"]
    service.store.set_setting("github_token", "ghp_test")
    with pytest.raises(BoardError, match="GitHub Project 缺少「Priority」单选字段"):
        service.sync_tasks()
    assert service.store.cards("task") == []


def test_a_move_on_the_task_board_writes_to_github_first(synced, github):
    result = synced.tool_move({"board": "task", "ids": ["桌面#154", "移动#154"], "status": "In review"})
    assert result.text == "已把 2 张卡片移到「In review」：[桌面#154]、[移动#154]。"
    assert github.writes == [
        ("set", "PVTI_persona-agent_154", "f_status", "s4"), ("set", "PVTI_persona-agent-mobile_154", "f_status", "s4"),
    ]
    assert synced.store.card("task", "desktop/154")["status"] == "In review"
    assert synced.store.card("task", "desktop/154")["doneAt"] is None


def test_moving_a_task_to_no_status_clears_the_field(synced, github):
    synced.tool_move({"board": "task", "ids": ["桌面#32"], "status": "无 Status"})
    assert github.writes == [("clear", "PVTI_persona-agent_32", "f_status")]
    assert synced.store.card("task", "desktop/32")["status"] is None
    synced.tool_move({"board": "task", "ids": ["桌面#32"], "status": "in_progress"})
    assert github.writes[-1] == ("set", "PVTI_persona-agent_32", "f_status", "s3")
    assert synced.store.card("task", "desktop/32")["status"] == "In progress"


def test_triage_on_the_task_board_sets_and_clears_the_two_fields(synced, github):
    result = synced.tool_update({"board": "task", "id": "桌面#7", "priority": None, "difficulty": "Hard"})
    assert result.text == "已修改 [桌面#7]：难度 未定 → Hard，优先级 P0 → 未定"
    assert sorted(github.writes) == [("clear", "PVTI_persona-agent_7", "f_priority"), ("set", "PVTI_persona-agent_7", "f_difficulty", "d1")]
    card = synced.store.card("task", "desktop/7")
    assert (card["fields"]["priority"], card["fields"]["difficulty"]) == (None, "Hard")


def test_a_failed_write_to_github_leaves_the_mirror_alone(synced, github):
    before = synced.store.card("task", "desktop/154")
    github.failure = "GitHub 返回：Item not found"
    result = synced.tool_move({"board": "task", "ids": ["桌面#154"], "status": "Done"})
    assert (result.outcome, result.text) == ("failed", "没有移动：桌面#154 写回 GitHub 失败：GitHub 返回：Item not found。")
    assert synced.store.card("task", "desktop/154") == before
    with pytest.raises(BoardError, match="写回 GitHub 失败"):
        synced.patch("task", "desktop/154", {"priority": "P2"})
    assert synced.store.card("task", "desktop/154") == before


def test_a_value_github_does_not_have_is_refused_before_anything_is_written(synced, github):
    meta = synced.task_meta()
    meta["fields"]["Priority"]["options"].pop("P3")
    synced.store.set_setting("task_fields", json.dumps(meta))
    with pytest.raises(BoardError, match="GitHub Project 的「Priority」没有「P3」这个选项"):
        synced.patch("task", "desktop/154", {"priority": "P3"})
    assert github.writes == [] and synced.store.card("task", "desktop/154")["fields"]["priority"] == "P1"


def test_the_task_board_cannot_change_a_title_a_body_or_its_repository(synced):
    for data, message in (({"title": "新标题"}, "标题和正文在 GitHub 上改"), ({"body": "新正文"}, "正文不能在这里改"),
                          ({"repo": "mobile"}, "仓库不能在这里改")):
        with pytest.raises(BoardError, match=message):
            synced.patch("task", "desktop/154", data)


def test_writing_to_the_task_board_needs_a_mirror_and_a_token(synced):
    synced.store.insert([{
        "board": "task", "id": "desktop/5", "title": "orphan", "body": None, "status": None, "fields": {}, "source": "synced",
        "createdAt": FIRST, "updatedAt": FIRST, "doneAt": None, "agentId": None, "sessionId": None,
    }])
    with pytest.raises(BoardError, match="还没有同步过"):
        synced.patch("task", "desktop/5", {"priority": "P1"})
    synced.clear_token()
    with pytest.raises(BoardError, match="还没有录入 GitHub Token"):
        synced.patch("task", "desktop/154", {"priority": "P2"})


def test_a_bare_issue_number_names_one_card_or_names_the_problem(synced):
    board = synced.definition("task")
    assert synced._locate(board, "32")[0]["id"] == "desktop/32"
    assert synced._locate(board, "desktop#32")[0]["id"] == "desktop/32"
    assert synced._locate(board, "移动/154")[0]["id"] == "mobile/154"
    ambiguous = synced._locate(board, "154")
    assert ambiguous[0] is None and ambiguous[1] == "两个仓库都有 #154，请带上仓库名，如 桌面#154 或 移动#154"
    assert synced._locate(board, "桌面#999")[1] == "没有找到 桌面#999"
    assert synced._locate(board, "输入#1")[1] == "编号 输入#1 不是看板任务的"
    assert synced._locate(board, "abc")[1] == "看板任务的编号无法识别，形如 桌面#154 或 移动#43"


def test_a_failed_sync_keeps_the_old_mirror_and_marks_it_stale(synced, github):
    before = synced.store.cards("task")
    synced.store.set_setting("task_synced_at", "2020-01-01T00:00:00.000Z")
    github.failure = "连不上 GitHub"
    with pytest.raises(BoardError, match="同步 GitHub 失败：连不上 GitHub"):
        synced.sync_tasks()
    assert synced.store.cards("task") == before
    assert synced.task_state() == {"configured": True, "syncedAt": "2020-01-01T00:00:00.000Z", "stale": True,
                                   "owner": "Code-MonkeyZhang", "project": 6}
    assert "任务看板上次同步于 " in synced.tool_list({}) and "上一次同步失败" in synced.tool_list({})
    # The next good sync clears the mark.
    github.failure = None
    synced.sync_tasks()
    assert synced.task_state()["stale"] is False and "上一次同步失败" not in synced.tool_list({})


def test_a_sync_that_just_ran_is_not_repeated(synced, github):
    fetches = github.fetches
    again = synced.sync_tasks()
    assert again["skipped"] is True and again["count"] == 4 and github.fetches == fetches
    assert synced.sync_tasks(force=True)["count"] == 4 and github.fetches == fetches + 1


def test_the_mirror_is_refreshed_only_when_it_is_old(synced, github):
    fetches = github.fetches
    synced.ensure_fresh()
    assert github.fetches == fetches
    synced.store.set_setting("task_synced_at", "2020-01-01T00:00:00.000Z")
    synced.ensure_fresh()
    assert github.fetches == fetches + 1 and synced.task_state()["stale"] is False
    github.failure = "连不上 GitHub"
    synced.store.set_setting("task_synced_at", "2020-01-01T00:00:00.000Z")
    synced.ensure_fresh()
    # The failing call never gets as far as counting as a fetch.
    assert github.fetches == fetches + 1 and synced.task_state()["stale"] is True


def test_the_mirror_is_not_refreshed_without_a_token(service, github):
    service.ensure_fresh()
    assert github.fetches == 0 and service.store.get_setting("task_synced_at") is None


def test_a_token_is_stored_only_after_github_accepted_it(service, github):
    assert service.task_state()["configured"] is False
    assert service.save_token(" ghp_ok ") == service.task_state() | {"login": "Code-MonkeyZhang"}
    assert service.task_state()["configured"] is True and service.store.get_setting("github_token") == "ghp_ok"
    github.failure = "Bad credentials"
    with pytest.raises(BoardError, match="Token 验证失败：Bad credentials"):
        service.save_token("ghp_bad")
    with pytest.raises(BoardError, match="Token 不能为空"):
        service.save_token("  ")
    assert service.store.get_setting("github_token") == "ghp_ok"
    assert service.clear_token()["configured"] is False


def test_the_mirror_is_replaced_as_one_unit(service, github):
    service.store.set_setting("github_token", "ghp_test")
    service.sync_tasks()
    assert len(service.store.cards("task")) == 4
    github.project["items"] = [issue(3)]
    service.sync_tasks(force=True)
    assert [card["id"] for card in service.store.cards("task")] == ["desktop/3"]


def test_the_sync_ttl_is_long_enough_to_avoid_a_request_per_call():
    assert SYNC_TTL_SECONDS >= 60


# --- Local files ---------------------------------------------------------------


def test_a_note_is_read_against_the_root_of_its_board(local, tmp_path):
    notes = tmp_path / "articles" / "收集"
    notes.mkdir(parents=True)
    (notes / "专访.md").write_text("# 专访\n要点", encoding="utf-8")
    note = local.read_note("input", "2")
    assert (note["name"], note["content"], note["truncated"]) == ("专访.md", "# 专访\n要点", False)
    with pytest.raises(BoardError, match="没有关联本地文件"):
        local.read_note("input", "1")


def test_a_note_outside_the_root_or_in_a_hidden_folder_is_refused(local, tmp_path):
    secret = tmp_path / "secret.txt"
    secret.write_text("hidden", encoding="utf-8")
    for link in ("../secret.txt", ".hidden/notes.md", "收集/../../secret.md"):
        local.store.update("input", "2", {"fields": {**local.store.card("input", "2")["fields"], "link": link}})
        with pytest.raises(BoardError, match="找不到这个文件"):
            local.read_note("input", "2")
    # An absolute path to a visible, small file is read as it is.
    local.store.update("input", "2", {"fields": {**local.store.card("input", "2")["fields"], "link": str(secret)}})
    assert local.read_note("input", "2")["content"] == "hidden"


def test_a_folder_is_named_as_such_instead_of_called_missing(local, tmp_path):
    (tmp_path / "articles" / "素材").mkdir(parents=True)
    local.store.update("input", "2", {"fields": {**local.store.card("input", "2")["fields"], "link": "素材"}})
    with pytest.raises(BoardError, match="这是一个文件夹"):
        local.read_note("input", "2")


def test_a_note_without_a_root_is_not_found(local):
    local.store.delete_setting("articles_root")
    with pytest.raises(BoardError, match="找不到这个文件"):
        local.read_note("input", "2")


def test_a_folder_opens_next_to_where_the_server_runs(local, tmp_path, monkeypatch):
    opened = []
    monkeypatch.setattr("boards.service._reveal", lambda path: opened.append(path))
    material = tmp_path / "study" / "framework" / "React"
    (material / "course" / "S12-usepopcorn" / "Original").mkdir(parents=True)
    (material / "ultimate-react-course" / "07-usepopcorn").mkdir(parents=True)
    local.open_folder("react/12", "transcripts")
    local.open_folder("react/12", "code")
    assert opened == [material / "course" / "S12-usepopcorn" / "Original", material / "ultimate-react-course" / "07-usepopcorn"]
    with pytest.raises(BoardError, match="这一章没有代码目录"):
        local.open_folder("javascript/3", "code")
    with pytest.raises(BoardError, match="找不到这个目录"):
        local.open_folder("react/1", "transcripts")
    with pytest.raises(BoardError, match="kind 取"):
        local.open_folder("react/12", "notes")
    assert len(opened) == 2


def test_a_code_folder_is_a_name_and_never_a_path(local, monkeypatch):
    monkeypatch.setattr("boards.service._reveal", lambda path: None)
    card = local.store.card("study", "react/12")
    local.store.update("study", "react/12", {"fields": {**card["fields"], "code": "../../etc"}})
    with pytest.raises(BoardError, match="这一章没有代码目录"):
        local.open_folder("react/12", "code")


def test_an_unknown_card_has_no_detail(service):
    for read in (lambda: service.card("input", "1"), lambda: service.read_note("input", "1"),
                 lambda: service.open_folder("react/1", "code")):
        with pytest.raises(CardNotFound):
            read()
