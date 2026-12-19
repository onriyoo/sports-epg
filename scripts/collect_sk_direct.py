import json
import re
import copy
import urllib.request
import urllib.parse
import xml.etree.ElementTree as ET

from pathlib import Path
from datetime import datetime, timedelta, timezone
from collections import Counter

API = "https://www.bworld.co.kr/services/live-schedule/btv-channel/day-frmt-list"

TARGETS = {
    "902": ("KBS드라마.kr", "KBS 드라마"),
    "900": ("MBC드라마.kr", "MBC 드라마"),
    "631": ("TV조선2.kr", "TV조선2"),
}

old_root = ET.parse("epg_sports.xml").getroot()
new_root = ET.parse("sports_update_tmp.xml").getroot()

old_channels = {
    c.get("id"): c for c in old_root.findall("channel")
}

new_channels = new_root.findall("channel")
new_ids = [c.get("id") for c in new_channels]

if len(new_ids) != len(set(new_ids)):
    raise SystemExit("신규 XML 중복 채널 발견")

for sid, (cid, name) in TARGETS.items():
    if cid not in old_channels:
        raise SystemExit(name + " 기존 채널 정보 없음")

today = datetime.now(timezone(timedelta(hours=9))).date()

days = [
    (today + timedelta(days=i)).strftime("%Y%m%d")
    for i in range(7)
]

programmes = []
direct_days = {}
counts = Counter()

print("===== SK 공식 API 자동 수집 =====")

for sid, (cid, name) in TARGETS.items():

    direct_days[cid] = []

    for day in days:

        params = urllib.parse.urlencode({
            "gubun": "day",
            "stdDt": day,
            "idSvc": sid
        })

        req = urllib.request.Request(
            API + "?" + params,
            headers={
                "User-Agent": "Mozilla/5.0",
                "Referer": "https://www.bworld.co.kr/services/live-schedule/btv"
            }
        )

        try:
            with urllib.request.urlopen(req, timeout=30) as response:
                data = json.loads(
                    response.read().decode("utf-8")
                )
        except Exception as e:
            raise SystemExit(f"{name} {day} API 오류: {e}")

        rows = data.get("result")

        if not isinstance(rows, list):
            raise SystemExit(f"{name} {day} 응답 형식 오류")

        daily = []

        for row in rows:

            if row.get("idSvc") != sid:
                continue

            if row.get("eventDt") != day:
                continue

            if row.get("delYn") == "Y":
                continue

            if row.get("dispYn") == "N":
                continue

            title = (row.get("nmTitle") or "").strip()
            start = row.get("dtEventStart", "")
            stop = row.get("dtEventEnd", "")

            if not title or len(start) != 14 or len(stop) != 14:
                continue

            if not start.isdigit() or not stop.isdigit():
                continue

            p = ET.Element("programme", {
                "start": start + " +0900",
                "stop": stop + " +0900",
                "channel": cid
            })

            ET.SubElement(
                p, "title", {"lang": "ko"}
            ).text = title

            desc = title
            synop = (row.get("nmSynop") or "").strip()

            if synop:
                desc += "\n" + synop

            ET.SubElement(
                p, "desc", {"lang": "ko"}
            ).text = desc

            genre_map = {
                "13": "예능",
                "1": "드라마"
            }

            genre = genre_map.get(str(row.get("cdGenre", "")))

            if genre:
                ET.SubElement(
                    p, "category", {"lang": "ko"}
                ).text = genre

            ep = re.search(r"(\d+)\s*회", title)

            if ep:
                ET.SubElement(
                    p, "episode-num",
                    {"system": "onscreen"}
                ).text = ep.group(1)

            if "(재)" in title or "재방송" in title:
                ET.SubElement(p, "previously-shown")

            rating_map = {
                "0": "전체 관람가",
                "7": "7세 이상 관람가",
                "12": "12세 이상 관람가",
                "15": "15세 이상 관람가",
                "19": "19세 이상 관람가"
            }

            rating = rating_map.get(str(row.get("cdRating", "")))

            if rating:
                r = ET.SubElement(p, "rating", {"system": "KR"})
                ET.SubElement(r, "value").text = rating

            daily.append(p)

        if len(daily) >= 3:
            programmes.extend(daily)
            direct_days[cid].append(day)
            counts[(cid, day)] = len(daily)

        print(day, name, len(daily), "개")

    if not direct_days[cid]:
        raise SystemExit(name + " 수집 데이터 부족. 게시 중단")

# 기존 신규 XML에 없는 채널 정보만 추가
existing_ids = {c.get("id") for c in new_root.findall("channel")}

for sid, (cid, name) in TARGETS.items():
    if cid not in existing_ids:
        new_root.append(copy.deepcopy(old_channels[cid]))

# 공식 API에서 정상 수집된 날짜만 기존 임시 데이터 교체
replace_keys = {
    (cid, day)
    for cid, dates in direct_days.items()
    for day in dates
}

for p in list(new_root.findall("programme")):
    key = (p.get("channel"), p.get("start", "")[:8])
    if key in replace_keys:
        new_root.remove(p)

for p in programmes:
    new_root.append(p)

# 채널 정보를 먼저 배치
children = list(new_root)
channels = [x for x in children if x.tag == "channel"]
others = [x for x in children if x.tag != "channel"]

new_root[:] = channels + others

final_ids = [c.get("id") for c in channels]

if len(final_ids) != len(set(final_ids)):
    raise SystemExit("채널 중복 발생")

for sid, (cid, name) in TARGETS.items():
    if cid not in final_ids:
        raise SystemExit(name + " 채널 연결 실패")

# 임시 파일 검증 후 교체
tmp = Path("sports_update_tmp.direct.xml")

ET.ElementTree(new_root).write(
    tmp,
    encoding="utf-8",
    xml_declaration=True
)

ET.parse(tmp)
tmp.replace("sports_update_tmp.xml")

Path("sports_sk_direct_days.json").write_text(
    json.dumps(direct_days, ensure_ascii=False, indent=2),
    encoding="utf-8"
)

print("\n===== SK 수집 완료 =====")

for cid, dates in direct_days.items():
    print(cid, dates)

print("추가 편성:", len(programmes))
