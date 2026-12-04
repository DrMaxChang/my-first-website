import json
import requests
from bs4 import BeautifulSoup
import time # 引入時間模組，用來暫停

print("開始執行進階爬蟲...")

headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

houses = []
url = "https://www.ptt.cc/bbs/Rent_apart/index.html"
pages_to_scrape = 3 # 設定要抓取幾頁

for i in range(pages_to_scrape):
    print(f"正在抓取第 {i+1} 頁...")
    response = requests.get(url, headers=headers)
    soup = BeautifulSoup(response.text, "html.parser")
    
    articles = soup.find_all("div", class_="r-ent")
    
    for article in articles:
        title_element = article.find("div", class_="title").find("a")
        
        if title_element:
            title = title_element.text.strip()
            
            if "公告" in title:
                continue
                
            link = "https://www.ptt.cc" + title_element["href"]
            
            # 【升級 A：資料清洗】從標題提取地點
            location = "台灣" # 預設值
            if title.startswith("[") and "]" in title:
                # 把 [無/台北/大安] 切割，拿出 台北/大安
                tag_text = title.split("]")[0].replace("[", "") # 變成 "無/台北/大安"
                parts = tag_text.split("/")
                if len(parts) >= 2:
                    location = "/".join(parts[1:]) # 把後面的部分組合起來
            
            houses.append({
                "id": len(houses) + 1,
                "title": title,
                "price": "詳見內文",
                "location": location, # 放入清洗後的地點
                "source": "PTT租屋版",
                "url": link
            })
            
    # 【升級 C：自動翻頁】找出「上頁」的按鈕連結
    paging_div = soup.find("div", class_="btn-group btn-group-paging")
    prev_page_link = paging_div.find_all("a")[1]["href"]
    url = "https://www.ptt.cc" + prev_page_link # 把網址換成上一頁的網址
    
    # 禮貌性暫停 1 秒，保護 PTT 伺服器
    time.sleep(1)

with open('houses.json', 'w', encoding='utf-8') as f:
    json.dump(houses, f, ensure_ascii=False, indent=2)

print(f"爬蟲執行完畢！共抓取 {len(houses)} 筆資料！")
