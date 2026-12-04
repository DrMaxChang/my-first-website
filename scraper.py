import json
import time
from pathlib import Path
from urllib.parse import urljoin

import requests
from bs4 import BeautifulSoup


# ===== 可以自行調整的設定 =====
BASE_URL = "https://www.ptt.cc"
START_URL = f"{BASE_URL}/bbs/Rent_apart/index.html"
PAGES_TO_SCRAPE = 3
REQUEST_INTERVAL = 2
REQUEST_TIMEOUT = 30

# 將資料存放在 scraper.py 所在的資料夾
OUTPUT_FILE = Path(__file__).resolve().parent / "houses.json"


def parse_title(title):
    """回傳文章分類與地點；未填地點時不自行猜測。"""
    category = ""
    location = "地點未提供"

    # 同時支援半形與全形方括號、斜線
    normalized = (
        title.strip()
        .replace("［", "[")
        .replace("］", "]")
        .replace("／", "/")
    )

    if normalized.startswith("[") and "]" in normalized:
        tag_text = normalized.split("]", 1)[0].lstrip("[")
        parts = [part.strip() for part in tag_text.split("/")]

        category = parts[0] if parts else ""
        location_parts = [part for part in parts[1:] if part]

        if location_parts:
            location = "/".join(location_parts)

    return category, location


def scrape_houses():
    houses = []
    seen_urls = set()
    seen_pages = set()
    current_url = START_URL

    with requests.Session() as session:
        session.headers.update({
            "User-Agent": "PersonalRentalAggregator/1.0",
            "Accept-Language": "zh-TW,zh;q=0.9",
        })

        for page_number in range(1, PAGES_TO_SCRAPE + 1):
            if current_url in seen_pages:
                print("已遇到重複頁面，停止翻頁。", flush=True)
                break

            seen_pages.add(current_url)
            print(
                f"正在抓取第 {page_number} 頁：{current_url}",
                flush=True,
            )

            response = session.get(
                current_url,
                timeout=REQUEST_TIMEOUT,
            )
            response.raise_for_status()
            response.encoding = "utf-8"

            soup = BeautifulSoup(response.text, "html.parser")
            articles = soup.select("div.r-ent")

            # 防止把錯誤頁、驗證頁或改版後的頁面當成正常資料
            if not articles:
                raise RuntimeError(
                    "找不到文章列表，可能是網站回應異常或結構已改變。"
                    "本次不更新 houses.json。"
                )

            for article in articles:
                title_element = article.select_one("div.title a")

                # 已刪除的文章可能沒有連結
                if title_element is None:
                    continue

                title = title_element.get_text(strip=True)
                href = title_element.get("href")

                if not title or not href:
                    continue

                if any(word in title for word in ("公告", "發文教學")):
                    continue

                category, location = parse_title(title)

                # 排除求租文章
                if category.startswith("徵"):
                    continue

                article_url = urljoin(BASE_URL, href)

                if article_url in seen_urls:
                    continue

                seen_urls.add(article_url)

                houses.append({
                    "id": len(houses) + 1,
                    "title": title,
                    "price": "詳見內文",
                    "location": location,
                    "source": "PTT租屋版",
                    "url": article_url,
                })

            print(
                f"第 {page_number} 頁完成，累計 {len(houses)} 筆資料。",
                flush=True,
            )

            if page_number >= PAGES_TO_SCRAPE:
                break

            # 依照按鈕文字尋找「上頁」，不依賴固定按鈕順序
            previous_page = None

            for link in soup.select("div.btn-group-paging a"):
                if "上頁" in link.get_text(strip=True):
                    previous_page = link.get("href")
                    break

            if not previous_page:
                print("沒有可用的上頁連結，停止翻頁。", flush=True)
                break

            current_url = urljoin(BASE_URL, previous_page)

            # 控制請求頻率；仍須遵守網站的資料存取規範
            time.sleep(REQUEST_INTERVAL)

    return houses


def save_houses(houses):
    if not houses:
        raise RuntimeError(
            "本次沒有取得符合條件的文章。"
            "為避免清空網站，保留原本的 houses.json。"
        )

    # 先寫入暫存檔，成功後才取代原本的資料檔
    temporary_file = OUTPUT_FILE.with_suffix(".json.tmp")

    try:
        with temporary_file.open("w", encoding="utf-8") as file:
            json.dump(houses, file, ensure_ascii=False, indent=2)
            file.write("\n")

        temporary_file.replace(OUTPUT_FILE)
    finally:
        if temporary_file.exists():
            temporary_file.unlink()

    print(
        f"更新完成！已將 {len(houses)} 筆資料寫入 houses.json。",
        flush=True,
    )


def main():
    print("開始執行 PTT 租屋資料擷取...", flush=True)

    try:
        houses = scrape_houses()
        save_houses(houses)
    except Exception as error:
        print(
            f"執行失敗：{error}\n"
            "未完成資料更新，請查看 GitHub Actions 的錯誤紀錄。",
            flush=True,
        )
        # 讓 GitHub Actions 正確顯示失敗，而不是誤報成功
        raise


if __name__ == "__main__":
    main()
