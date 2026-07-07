# -*- coding: utf-8 -*-
"""每週行程 + 早餐菜單推播到 LINE Bot。

用法:
  python weekly_push.py --mode cron         # 排程觸發:比對 settings 的推播日/時,符合才發送(行程+菜單)
  python weekly_push.py --mode send_weekly  # 立即發送本週行程(含菜單)
  python weekly_push.py --mode send_menu    # 立即只發送一週早餐菜單

環境變數:
  LINE_CHANNEL_ACCESS_TOKEN
"""
import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone

import requests

TW = timezone(timedelta(hours=8))
DAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"]
DAYZH = {"Mon": "週一", "Tue": "週二", "Wed": "週三", "Thu": "週四",
         "Fri": "週五", "Sat": "週六", "Sun": "週日"}
SETTINGS_PATH = os.path.join(os.path.dirname(__file__), "settings.json")

GREEN = "#1F7A54"
GREEN_SOFT = "#E3F0E9"
YOLK = "#B8860B"
YOLK_SOFT = "#FBF0D5"
INK = "#22302B"
MUTED = "#7C8A82"


def load_settings():
    with open(SETTINGS_PATH, encoding="utf-8") as f:
        return json.load(f)


def week_dates(now):
    """回傳本週(從今天起 7 天)的 (date, day_key) 列表。"""
    return [((now + timedelta(days=i)).date(), DAYS[(now + timedelta(days=i)).weekday()])
            for i in range(7)]


# ---------- Flex bubbles ----------

def text(content, **kw):
    return {"type": "text", "text": content, **kw}


def schedule_bubble(settings, now):
    rows = []
    office = settings.get("office", {})
    events = settings.get("family_events", [])

    for d, day_key in week_dates(now):
        items = []
        if day_key in office:
            items.append(("🏢", f"{office[day_key]} 進公司", GREEN))
        for ev in events:
            if ev.get("date") == d.isoformat():
                t = f"{ev.get('time', '')} " if ev.get("time") else ""
                items.append(("👨‍👩‍👧", f"{t}{ev['title']}", INK))
        if not items:
            continue
        date_label = f"{DAYZH[day_key]} {d.month}/{d.day}"
        contents = [text(date_label, size="sm", weight="bold", color=INK, flex=0)]
        lines = [text(f"{icon} {desc}", size="sm", color=color, wrap=True)
                 for icon, desc, color in items]
        rows.append({
            "type": "box", "layout": "vertical", "spacing": "xs",
            "paddingAll": "8px", "backgroundColor": "#FFFFFF", "cornerRadius": "8px",
            "contents": contents + lines,
        })

    if not rows:
        rows = [text("本週沒有排定的行程 ☕", size="sm", color=MUTED, align="center")]

    return {
        "type": "bubble",
        "header": {
            "type": "box", "layout": "vertical", "backgroundColor": GREEN,
            "paddingAll": "14px",
            "contents": [
                text("📅 本週行程", weight="bold", size="lg", color="#FFFFFF"),
                text(f"{now.month}/{now.day} 起未來 7 天", size="xs", color=GREEN_SOFT),
            ],
        },
        "body": {
            "type": "box", "layout": "vertical", "spacing": "sm",
            "backgroundColor": "#F4F6F2", "paddingAll": "12px",
            "contents": rows,
        },
    }


def menu_bubble(settings, now):
    breakfast = settings.get("breakfast", {})
    rows = []
    for d, day_key in week_dates(now):
        menu = breakfast.get(day_key, "—")
        rows.append({
            "type": "box", "layout": "horizontal", "spacing": "md", "paddingAll": "6px",
            "contents": [
                text(f"{DAYZH[day_key]} {d.month}/{d.day}", size="sm",
                     weight="bold", color=YOLK, flex=3),
                text(menu, size="sm", color=INK, wrap=True, flex=7),
            ],
        })
    return {
        "type": "bubble",
        "header": {
            "type": "box", "layout": "vertical", "backgroundColor": "#F0B429",
            "paddingAll": "14px",
            "contents": [
                text("🍳 一週早餐菜單", weight="bold", size="lg", color="#4A3800"),
                text("每天的早餐安排", size="xs", color="#8A6A00"),
            ],
        },
        "body": {
            "type": "box", "layout": "vertical",
            "backgroundColor": YOLK_SOFT, "paddingAll": "10px",
            "contents": rows,
        },
    }


# ---------- 發送 ----------

def push(token, to_list, alt_text, bubbles):
    msg = {"type": "flex", "altText": alt_text,
           "contents": bubbles[0] if len(bubbles) == 1
           else {"type": "carousel", "contents": bubbles}}
    ok = True
    for uid in to_list:
        r = requests.post(
            "https://api.line.me/v2/bot/message/push",
            headers={"Authorization": f"Bearer {token}",
                     "Content-Type": "application/json"},
            json={"to": uid, "messages": [msg]}, timeout=15,
        )
        if r.status_code != 200:
            print(f"push to {uid[:8]}... failed: {r.status_code} {r.text}")
            ok = False
        else:
            print(f"push to {uid[:8]}... OK")
    return ok


def prune_old_events(settings, now):
    """移除已過期的活動,回傳是否有變動(由 workflow 決定要不要 commit)。"""
    today = now.date().isoformat()
    before = len(settings.get("family_events", []))
    settings["family_events"] = [
        e for e in settings.get("family_events", [])
        if not e.get("date") or e["date"] >= today
    ]
    if len(settings["family_events"]) != before:
        with open(SETTINGS_PATH, "w", encoding="utf-8") as f:
            json.dump(settings, f, ensure_ascii=False, indent=2)
        return True
    return False


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--mode", required=True,
                        choices=["cron", "send_weekly", "send_menu"])
    args = parser.parse_args()

    token = os.environ.get("LINE_CHANNEL_ACCESS_TOKEN")
    if not token:
        sys.exit("缺少 LINE_CHANNEL_ACCESS_TOKEN")

    settings = load_settings()
    now = datetime.now(TW)
    to_list = settings.get("push_to", [])
    if not to_list:
        sys.exit("settings.json 的 push_to 是空的,請先在設定頁儲存一次")

    if args.mode == "cron":
        wp = settings.get("weekly_push", {})
        if DAYS[now.weekday()] != wp.get("day") or now.hour != int(wp.get("hour", -1)):
            print(f"非推播時間({DAYS[now.weekday()]} {now.hour}時),跳過")
            return
        bubbles = [schedule_bubble(settings, now), menu_bubble(settings, now)]
        alt = "📅 本週行程與早餐菜單來囉!"
    elif args.mode == "send_weekly":
        bubbles = [schedule_bubble(settings, now), menu_bubble(settings, now)]
        alt = "📅 本週行程來囉!"
    else:  # send_menu
        bubbles = [menu_bubble(settings, now)]
        alt = "🍳 一週早餐菜單來囉!"

    if not push(token, to_list, alt, bubbles):
        sys.exit(1)
    prune_old_events(settings, now)


if __name__ == "__main__":
    main()
