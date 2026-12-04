import json
import re
import time
import unicodedata
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://www.ptt.cc"
OUTPUT_FILE = Path(__file__).resolve().parent / "houses.json"
TIMEOUT = 30
REQUEST_INTERVAL = 2

# 先限制文章數，避免每小時產生過多請求。
# 售屋最多讀取 10 頁、保留 30 篇；租屋 3 頁、保留 30 篇。
SOURCES = [
    {
        "board": "home-sale",
        "source": "PTT房屋買賣版",
        "type": "sale",
        "pages": 10,
        "limit": 30,
    },
    {
        "board": "Rent_apart",
        "source": "PTT租屋版",
        "type": "rent",
        "pages": 3,
        "limit": 30,
    },
]

CITIES = [
    "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市",
    "基隆市", "新竹市", "新竹縣", "苗栗縣", "彰化縣", "南投縣",
    "雲林縣", "嘉義市", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣",
    "臺東縣", "澎湖縣", "金門縣", "連江縣",
]

CITY_ALIASES = {
    "臺北": "臺北市", "北市": "臺北市", "新北": "新北市",
    "桃園": "桃園市", "臺中": "臺中市", "臺南": "臺南市",
    "高雄": "高雄市", "基隆": "基隆市",
    "新竹": "新竹（縣市未明）", "嘉義": "嘉義（縣市未明）",
    "苗栗": "苗栗縣", "彰化": "彰化縣", "南投": "南投縣",
    "雲林": "雲林縣", "屏東": "屏東縣", "宜蘭": "宜蘭縣",
    "花蓮": "花蓮縣", "臺東": "臺東縣", "澎湖": "澎湖縣",
    "金門": "金門縣", "連江": "連江縣", "馬祖": "連江縣",
}


def parse_title(title):
    text = unicodedata.normalize("NFKC", title).strip()
    match = re.match(r"^\[([^\]]*)\]", text)

    if not match:
        return "", "地點未提供", "地點未提供"

    parts = [part.strip() for part in match.group(1).split("/")]
    category = parts[0]
    location = "/".join(part for part in parts[1:] if part)
    location = location or "地點未提供"

    region = parts[1].replace("台", "臺") if len(parts) > 1 else ""
    city = region if region in CITIES else CITY_ALIASES.get(
        region, "地點未提供"
    )
    return category, location, city


def is_listing(title, category, kind):
    if any(word in title for word in (
        "公告", "發文教學", "已售", "售出", "已出租", "已租出"
    )):
        return False

    if kind == "sale":
        return category in {"賣", "賣屋"}

    return category in {"無", "有", "租", "出租"}


def validate_url(url, board):
    parsed = urlparse(url)
    if (
        parsed.scheme != "https"
        or parsed.netloc != "www.ptt.cc"
        or not parsed.path.startswith(f"/bbs/{board}/")
    ):
        raise RuntimeError(f"連結不符合預期：{url}")
    return url


def get_soup(session, url):
    time.sleep(REQUEST_INTERVAL)
    response = session.get(url, timeout=TIMEOUT)
    response.raise_for_status()
    response.encoding = "utf-8"
    return BeautifulSoup(response.text, "html.parser")


def get_article_text(soup):
    main = soup.select_one("#main-content")
    if main is None:
        raise RuntimeError("文章沒有 main-content，可能回應異常。")

    # 移除作者資料、推文與頁尾，避免誤抓留言或其他內容。
    for node in main.select(
        ".article-metaline, .article-metaline-right, .push, .f2"
    ):
        node.decompose()

    text = main.get_text()
    return text.split("\n--", 1)[0]


def extract_price(text, kind):
    """
    保守擷取價格：
    僅接受明確欄位、一個數字、可判斷的單位。
    不解析價格區間、降價歷程或多組金額。
    """
    if kind == "sale":
        labels = r"(?:房屋總價|出售總價|售屋總價|總售價|總價|售價|開價)"
    else:
        labels = r"(?:每月租金|每月租費|月租金|月租費|租金|月租)"

    field_pattern = re.compile(
        r"^\s*(?:[■◆●◎※★]\s*)?"
        r"(?:\d+\s*[.、)]\s*)?"
        + labels
        + r"(?:\s*[（(][^()（）]*[）)])?"
        + r"\s*[:：]\s*(.+)$"
    )
    number_pattern = r"\d+(?:,\d{3})*(?:\.\d+)?"
    candidates = []

    for raw_line in text.splitlines():
        line = unicodedata.normalize("NFKC", raw_line)
        match = field_pattern.match(line)
        if not match:
            continue

        value = match.group(1).strip()

        # 多個數字可能是價格區間、管理費、車位價格或降價歷程。
        numbers = re.findall(number_pattern, value)
        if len(numbers) != 1:
            continue

        if re.search(r"[~～→↓<>]|起價|起跳|每坪|/坪|一坪", value):
            continue

        amount_match = re.search(
            r"(?<![\d.])(" + number_pattern + r")\s*(萬元|萬|元)",
            value,
        )

        if amount_match:
            amount = float(amount_match.group(1).replace(",", ""))
            unit = amount_match.group(2)
        else:
            # 只在欄位本身明確寫出單位時，接受沒有單位的數字。
            if not re.fullmatch(number_pattern, value):
                continue

            amount = float(value.replace(",", ""))
            field_name = line.split(":", 1)[0]

            if re.search(r"\(.*萬.*\)", field_name):
                unit = "萬"
            elif re.search(r"\(.*元.*\)", field_name):
                unit = "元"
            else:
                continue

        if amount <= 0:
            continue

        if kind == "sale":
            amount_wan = amount if unit in {"萬", "萬元"} else amount / 10000
            candidates.append((amount_wan, line.strip()))
        else:
            amount_yuan = amount * 10000 if unit in {"萬", "萬元"} else amount
            candidates.append((amount_yuan, line.strip()))

    unique_amounts = {amount for amount, _ in candidates}

    # 多個價格欄位不一致時，不自行挑選其中一個。
    if len(unique_amounts) != 1:
        return {
            "price": "價格未能辨識",
            "price_value": None,
            "price_unit": "萬元" if kind == "sale" else "元/月",
            "price_evidence": "",
        }

    amount = candidates[0][0]
    number = f"{amount:,.2f}".rstrip("0").rstrip(".")
    unit = "萬元" if kind == "sale" else "元/月"

    return {
        "price": f"{number} {unit}",
        "price_value": amount,
        "price_unit": unit,
        "price_evidence": candidates[0][1],
    }


def scrape_source(session, source, updated_at):
    board = source["board"]
    url = f"{BASE_URL}/bbs/{board}/index.html"
    visited_pages = set()
    seen_articles = set()
    listings = []

    # 先收集列表，保留較新的文章優先。
    for page in range(1, source["pages"] + 1):
        if url in visited_pages:
            break
        visited_pages.add(url)

        print(f"{source['source']} 第 {page} 頁", flush=True)
        soup = get_soup(session, validate_url(url, board))
        articles = soup.select("div.r-ent")
        if not articles:
            raise RuntimeError(f"{source['source']} 找不到文章列表。")

        for article in reversed(articles):
            # 跳過列表上的置底文章。
            if article.find_previous_sibling(
                "div", class_="r-list-sep"
            ) is not None:
                continue

            link = article.select_one("div.title a")
            if link is None or not link.get("href"):
                continue

            title = link.get_text(strip=True)
            category, location, city = parse_title(title)
            if not is_listing(title, category, source["type"]):
                continue

            article_url = validate_url(
                urljoin(BASE_URL, link["href"]), board
            )
            if article_url in seen_articles:
                continue
            seen_articles.add(article_url)

            listings.append({
                "id": article_url,
                "title": title,
                "location": location,
                "city": city,
                "type": source["type"],
                "source": source["source"],
                "url": article_url,
                "updated_at": updated_at,
            })
            if len(listings) >= source["limit"]:
                break

        if len(listings) >= source["limit"]:
            break

        previous = next(
            (
                link.get("href")
                for link in soup.select("div.btn-group-paging a")
                if "上頁" in link.get_text(strip=True)
                and link.get("href")
            ),
            None,
        )
        if not previous:
            break
        url = urljoin(BASE_URL, previous)

    if not listings:
        raise RuntimeError(f"{source['source']} 沒有符合條件的文章。")

    # 再讀每篇文章，解析價格；不把完整內文放進公開 JSON。
    for index, house in enumerate(listings, 1):
        print(
            f"{source['source']} 解析價格 {index}/{len(listings)}",
            flush=True,
        )
        soup = get_soup(session, house["url"])
        text = get_article_text(soup)
        house.update(extract_price(text, source["type"]))

    return listings


def main():
    taiwan_timezone = timezone(timedelta(hours=8))
    updated_at = datetime.now(taiwan_timezone).isoformat(
        timespec="seconds"
    )
    houses = []

    try:
        with requests.Session() as session:
            session.headers.update({
                "User-Agent": "PersonalHousingAggregator/1.0",
                "Accept-Language": "zh-TW,zh;q=0.9",
            })
            for source in SOURCES:
                houses.extend(
                    scrape_source(session, source, updated_at)
                )

        temporary_file = OUTPUT_FILE.with_suffix(".json.tmp")
        try:
            temporary_file.write_text(
                json.dumps(houses, ensure_ascii=False, indent=2) + "\n",
                encoding="utf-8",
            )
            temporary_file.replace(OUTPUT_FILE)
        finally:
            if temporary_file.exists():
                temporary_file.unlink()

        sale_count = sum(h["type"] == "sale" for h in houses)
        rent_count = sum(h["type"] == "rent" for h in houses)
        price_count = sum(h["price_value"] is not None for h in houses)

        print(
            f"更新完成：售屋 {sale_count} 筆、租屋 {rent_count} 筆；"
            f"成功辨識價格 {price_count} 筆。",
            flush=True,
        )

    except Exception as error:
        print(
            f"更新失敗：{error}\n保留原本的 houses.json。",
            flush=True,
        )
        raise


if __name__ == "__main__":
    main()
