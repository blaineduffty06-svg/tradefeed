"""Outside alarm for the trading server.

Reads feed/heartbeat.json (written by the server every 10 minutes) and sends a
private Telegram message when the server goes quiet or reports a problem, and
another when it recovers. A quiet market is not a problem: the heartbeat does
not depend on trades.
"""
import datetime as dt
import json
import os
import sys
import urllib.error
import urllib.request
from pathlib import Path

STALE_MIN = 40          # missed about four heartbeats
OFFLINE_MIN = 45        # broker connection down this long before it counts
REMIND_HOURS = 12       # repeat an alarm that is still on
EXPECTED = {            # what the server calls each EA -> plain name
    "Prop_TagAndBag_V4_1": "Tag and Bag", "Prop_WeekBreak": "Weekly Breakout",
    "Prop_KeltnerTrend": "Keltner Trend", "Prop_BandWalk": "Band Walk",
    "Prop_MomentumPct": "Momentum", "HAStreak_EA": "Heikin-Ashi Streak",
    "MetalMomentum_EA": "Metal Momentum",
}
STOPS = {"TNB": "Tag and Bag", "WB": "Weekly Breakout", "KT": "Keltner Trend", "BW": "Band Walk",
         "MP": "Momentum", "HA": "Heikin-Ashi Streak", "MM": "Metal Momentum", "TARGET": "profit target"}


def parse(t):
    return dt.datetime.fromisoformat(t.replace("Z", "+00:00"))


def iso(t):
    return t.strftime("%Y-%m-%dT%H:%M:%SZ")


def weekend(now):
    """Gold is shut from Friday 22:00 to Sunday 23:00 UTC, when brokers do maintenance."""
    d, h = now.weekday(), now.hour
    return (d == 4 and h >= 22) or d == 5 or (d == 6 and h < 23)


def problems(hb, state, now):
    """Returns {key: message}. Updates state['offline_since']."""
    age = (now - parse(hb["utc"])).total_seconds() / 60
    if age > STALE_MIN:
        return {"silent": f"No signal from the trading server for {age:.0f} minutes. "
                          "MT5 or the VPS has probably stopped. Log in to the VPS and check MT5 is open."}
    out = {}
    if not hb["connected"]:
        since = parse(state.setdefault("offline_since", hb["utc"]))
        if (now - since).total_seconds() / 60 >= OFFLINE_MIN and not weekend(now):
            out["offline"] = "MT5 is open but not connected to the broker."
    else:
        state.pop("offline_since", None)
        if not hb["account_ok"]:
            out["account"] = "The broker is not allowing trades on this account. The demo may have expired."
    if not hb["algo"]:
        out["algo"] = "The Algo Trading button is off in MT5, so no bot can trade."
    missing = [n for k, n in EXPECTED.items() if k not in hb["eas"]]
    if missing:
        out["missing"] = "Not running: " + ", ".join(missing) + "."
    if hb["stops"]:
        out["stops"] = "Safety stop has switched off: " + ", ".join(sorted(STOPS.get(s, s) for s in hb["stops"])) + "."
    return out


def step(hb, state, now):
    """One check. Returns (message or None, new state)."""
    state = dict(state)
    probs = problems(hb, state, now)
    before = state.get("problems", {})
    msg = None
    # "silent" text holds a changing number of minutes, so compare it by key only
    sig = {k: ("" if k == "silent" else v) for k, v in probs.items()}
    if probs:
        due = now - parse(state["sent"]) >= dt.timedelta(hours=REMIND_HOURS) if state.get("sent") else True
        if sig != before or due:
            msg = "\U0001F6A8 Bot alarm\n" + "\n".join(probs.values())
            state["sent"] = iso(now)
    elif before:
        msg = "\u2705 All fixed. The server and all 7 bots are running."
        state.pop("sent", None)
    state["problems"] = sig
    return msg, state


def send(text):
    body = json.dumps({"chat_id": os.environ["TG_CHAT_ID"].strip(), "text": text}).encode()
    url = f"https://api.telegram.org/bot{os.environ['TG_BOT_TOKEN'].strip()}/sendMessage"
    req = urllib.request.Request(url, body, {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(req, timeout=20).read()
    except urllib.error.HTTPError as e:
        # the reply explains the fault; the URL (which holds the token) is never printed
        sys.exit(f"Telegram refused the message: {e.code} {e.read().decode(errors='replace')[:200]}")


def main():
    hb_file, state_file = Path("feed/heartbeat.json"), Path("alarm/state.json")
    if os.environ.get("TEST") == "true":
        send("\u2705 Test: the bot alarm can reach you. You only hear from it when something breaks.")
        print("test message sent")
        return
    if not hb_file.exists():
        print("no heartbeat yet: the server part is not installed")
        return
    if not os.environ.get("TG_BOT_TOKEN") or not os.environ.get("TG_CHAT_ID"):
        print("::warning::alarm is off until the TG_BOT_TOKEN and TG_CHAT_ID secrets are added")
        return
    state = json.loads(state_file.read_text()) if state_file.exists() else {}
    msg, new = step(json.loads(hb_file.read_text()), state, dt.datetime.now(dt.timezone.utc))
    if msg:
        send(msg)
    print("problems:", ", ".join(new["problems"]) or "none")
    if new != state:
        state_file.write_text(json.dumps(new, indent=1) + "\n")


if __name__ == "__main__":
    main()
