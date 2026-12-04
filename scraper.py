import json
import requests
from bs4 import BeautifulSoup

print("開始執行爬蟲...")

# 1. 設定目標網址 (PTT 租屋版)
url = "https://www.ptt.cc/bbs/Rent_apart/index.html"

# 偽裝成一般瀏覽器，避免被網站拒絕
headers = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/91.0.4472.124 Safari/537.36"
}

# 2. 發送請求，抓取網頁原始碼
response = requests.get(url, headers=headers)
soup = BeautifulSoup(response.text, "html.parser")

houses = []
# 3. 在網頁原始碼中，找出所有代表文章的區塊 (class="r-ent")
articles = soup.find_all("div", class_="r-ent")

for article in articles:
    # 找出文章的標題和連結
    title_element = article.find("div", class_="title").find("a")
    
    if title_element:
        title = title_element.text.strip()
        
        # 排除掉版主發的公告文
        if "公告" in title:
            continue
            
        link = "https://www.ptt.cc" + title_element["href"]
        
        # 把抓到的資料整理成我們要的格式
        houses.append({
            "id": len(houses) + 1,
            "title": title,
            "price": "詳見內文", # PTT 列表通常不寫價格，所以提示去內文看
            "location": "台灣", 
            "source": "PTT租屋版",
            "url": link
        })

# 4. 將抓到的真實資料寫入 houses.json 檔案
with open('houses.json', 'w', encoding='utf-8') as f:
    json.dump(houses, f, ensure_ascii=False, indent=2)

print(f"爬蟲執行完畢！成功抓取 {len(houses)} 筆真實租屋資料！")
