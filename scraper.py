import json
import random
from datetime import datetime

# 取得現在的時間
now = datetime.now().strftime("%H:%M:%S")

# 模擬爬蟲抓到的新資料 (價格會隨機變動，標題會加上更新時間)
new_houses = [
  {
    "id": 1,
    "title": f"信義區精美套房 (更新時間: {now})",
    "price": random.randint(12000, 18000), # 產生 12000~18000 的隨機價格
    "location": "台北市信義區",
    "source": "自動機器人",
    "url": "#"
  },
  {
    "id": 2,
    "title": f"近捷運採光兩房 (更新時間: {now})",
    "price": random.randint(20000, 28000),
    "location": "新北市板橋區",
    "source": "自動機器人",
    "url": "#"
  }
]

# 將新資料寫入 houses.json 檔案
with open('houses.json', 'w', encoding='utf-8') as f:
    json.dump(new_houses, f, ensure_ascii=False, indent=2)

print("資料更新成功！")
