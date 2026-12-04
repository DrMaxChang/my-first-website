import json
import re
import time
from datetime import datetime, timedelta, timezone
from pathlib import Path
from urllib.parse import urljoin, urlparse

import requests
from bs4 import BeautifulSoup


BASE_URL = "https://www.ptt.cc"
OUTPUT_FILE = Path(__file__).resolve().parent / "houses.json"
REQUEST_TIMEOUT = 30
REQUEST_INTERVAL = 2

# 售屋版討論文章較多，因此多讀幾頁。
# 這是讀取頁數，不是保證取得的物件數。
SOURCES = [
    {
        "board": "home-sale",
        "name": "PTT房屋買賣版",
        "type": "sale",
        "pages": 10,
    },
    {
        "board": "Rent_apart",
        "name": "PTT租屋版",
        "type": "rent",
        "pages": 3,
    },
]

CITIES = [
    "臺北市", "新北市", "桃園市", "臺中市", "臺南市", "高雄市",
    "基隆市", "新竹市", "新竹縣", "苗栗縣", "彰化縣", "南投縣",
    "雲林縣", "嘉義市", "嘉義縣", "屏東縣", "宜蘭縣", "花蓮縣",
    "臺東縣", "澎湖縣", "金門縣", "連江縣",
]

# 無法從「新竹」「嘉義」判斷是縣或市，不自行猜測。
CITY_ALIASES = {
    "臺北": "臺北市",
    "北市": "臺北市",
    "新北": "新北市",
    "桃園": "桃園市",
    "臺中": "臺中市",
    "臺南": "臺南市",
    "高雄": "高雄市",
    "基隆": "基隆市",
    "新竹": "新竹（縣市未明）",
    "苗栗": "苗栗縣",
    "彰化": "彰化縣",
    "南投": "南投縣",
    "雲林": "雲林縣",
    "嘉義": "嘉義（縣市未明）",
    "屏東": "屏東縣",
    "宜蘭": "宜蘭縣",
    "花蓮": "花蓮縣",
    "臺東": "臺東縣",
    "澎湖": "澎湖縣",
    "金門": "金門縣",
    "連江": "連江縣",
    "馬祖": "連江縣",
}


def parse_title(title):
    normalized = (
        title.strip()
        .replace("［", "[")
        .replace("］", "]")
        .replace("／", "/")
    )

    match = re.match(r"^\[([^\]]*)\]", normalized)
    if not match:
        return "", "地點未提供", "地點未提供"

    parts = [part.strip() for part in match.group(1).split("/")]
    category = parts[0] if parts else ""
    location_parts = [part for part in parts[1:] if part]
    location = "/".join(location_parts) or "地點未提供"

    # 只根據分類中的第一個地區欄位判斷縣市。
    # 若第一個地區空白，即使有其他地區文字也不猜測縣市。
    region = parts[1].replace("台", "臺") if len(parts) > 1 else ""

    if region in CITIES:
        city = region
    else:
        city = CITY_ALIASES.get(region, "地點未提供")

    return category, location, city


def is_listing(title, category, listing_type):
    if any(word in title for word in (
        "公告", "發文教學", "已售", "售出", "已出租", "已租出"
    )):
        return False

    if listing_type == "sale":
        # 不收買屋需求、新聞、討論或回覆文章。
        return category in {"賣", "賣屋"}

    # Rent_apart 的「無／有」分類通常指是否收仲介費，
    # 不代表是否有房屋可租。
    return category in {"無", "有", "租", "出租"}


def fetch_page(session, url):
    print(f"讀取：{url}", flush=True)
    response = session.get(url, timeout=REQUEST_TIMEOUT)
    response.raise_for_status()
    response.encoding = "utf-8"

    soup = BeautifulSoup(response.text, "html.parser")
    if not soup.select("div.r-ent"):
        raise RuntimeError(
            f"找不到文章列表：{url}。可能被限制存取或網站結構改變。"
        )
    return soup


def scrape_source(session, source, updated_at):
    url = f"{BASE_URL}/bbs/{source['board']}/index.html"
    houses = []
    visited_pages = set()
    seen_articles = set()

    for page in range(1, source["pages"] + 1):
        if url in visited_pages:
            break
        visited_pages.add(url)

        # 所有請求之間保留間隔，包括切換資料來源。
        time.sleep(REQUEST_INTERVAL)
        print(
            f"{source['name']}：第 {page}/{source['pages']} 頁",
            flush=True,
        )
        soup = fetch_page(session, url)

        for article in soup.select("div.r-ent"):
            link = article.select_one("div.title a")
            if link is None:
                continue

            title = link.get_text(strip=True)
            href = link.get("href")
            if not title or not href:
                continue

            category, location, city = parse_title(title)
            if not is_listing(title, category, source["type"]):
                continue

            article_url = urljoin(BASE_URL, href)
            parsed_url = urlparse(article_url)

            if (
                parsed_url.scheme != "https"
                or parsed_url.netloc != "www.ptt.cc"
                or not parsed_url.path.startswith(
                    f"/bbs/{source['board']}/"
                )
            ):
                continue

            if article_url in seen_articles:
                continue
            seen_articles.add(article_url)

            houses.append({
                "id": article_url,
                "title": title,
                "price": "售價詳見內文"
                    if source["type"] == "sale"
                    else "租金詳見內文",
                "location": location,
                "city": city,
                "type": source["type"],
                "source": source["name"],
                "url": article_url,
                "updated_at": updated_at,
            })

        print(f"目前取得 {len(houses)} 筆", flush=True)

        previous_url = None
        for link in soup.select("div.btn-group-paging a"):
            if "上頁" in link.get_text(strip=True):
                previous_url = link.get("href")
                break

        if not previous_url:
            break

        next_url = urljoin(BASE_URL, previous_url)
        parsed_next = urlparse(next_url)
        if (
            parsed_next.scheme != "https"
            or parsed_next.netloc != "www.ptt.cc"
            or not parsed_next.path.startswith(
                f"/bbs/{source['board']}/"
            )
        ):
            raise RuntimeError("上頁連結不符合預期，停止更新。")
        url = next_url

    if not houses:
        raise RuntimeError(
            f"{source['name']} 在本次讀取範圍內沒有符合的刊登文章。"
            "保留原資料；可檢查分類格式或增加頁數。"
        )

    return houses


def main():
    taiwan_timezone = timezone(timedelta(hours=8))
    houses = []

    try:
        # 此時間表示本次資料擷取開始時間，不是文章刊登時間。
        updated_at = datetime.now(taiwan_timezone).isoformat(
            timespec="seconds"
        )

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

        sale_count = sum(house["type"] == "sale" for house in houses)
        rent_count = sum(house["type"] == "rent" for house in houses)

        print(
            f"更新完成：售屋 {sale_count} 筆，租屋 {rent_count} 筆。",
            flush=True,
        )

    except Exception as error:
        print(
            f"更新失敗：{error}\n原本的 houses.json 不會被覆蓋。",
            flush=True,
        )
        raise


if __name__ == "__main__":
    main()
