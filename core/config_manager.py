import json
import os
import sys

if getattr(sys, "frozen", False):
    BASE_DIR = os.path.dirname(os.path.abspath(sys.executable))
else:
    BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
CONFIG_FILE = os.path.join(BASE_DIR, "app_config.json")

if BASE_DIR not in sys.path:
    sys.path.insert(0, BASE_DIR)

DEFAULT_CONFIG = {
    "api_key": "",
    "save_api_key": True,
    "model": "gemini-3.5-flash-lite",
    "publish_date": "03/10/2026",
    "concurrent_accounts": 2,
    "accounts": [
        {
            "id": "acc_1",
            "alias": "tiktok1",
            "enabled": True,
            "folder": "C:/Users/PC/Desktop/Today",
            "music": "Không thêm nhạc",
            "rows": [
                {
                    "idx": f"{i+1:02d}",
                    "time": f"{8+i:02d}:00",
                    "video": f"{i+1:02d}.*",
                    "link": "",
                    "product_id": "",
                    "title": "",
                    "caption": "",
                    "hashtag": "",
                    "cart_name": ""
                } for i in range(10)
            ]
        },
        {
            "id": "acc_2",
            "alias": "tiktok2",
            "enabled": True,
            "folder": "C:/Users/PC/Desktop/Today",
            "music": "Không thêm nhạc",
            "rows": [
                {
                    "idx": f"{i+1:02d}",
                    "time": f"{8+i:02d}:00",
                    "video": f"{i+1:02d}.*",
                    "link": "",
                    "product_id": "",
                    "title": "",
                    "caption": "",
                    "hashtag": "",
                    "cart_name": ""
                } for i in range(10)
            ]
        },
        {
            "id": "acc_3",
            "alias": "tiktok3",
            "enabled": True,
            "folder": "C:/Users/PC/Desktop/Today",
            "music": "Không thêm nhạc",
            "rows": [
                {
                    "idx": f"{i+1:02d}",
                    "time": f"{8+i:02d}:00",
                    "video": f"{i+1:02d}.*",
                    "link": "",
                    "product_id": "",
                    "title": "",
                    "caption": "",
                    "hashtag": "",
                    "cart_name": ""
                } for i in range(10)
            ]
        }
    ]
}

class ConfigManager:
    @staticmethod
    def load_config():
        if os.path.exists(CONFIG_FILE):
            try:
                with open(CONFIG_FILE, "r", encoding="utf-8") as f:
                    data = json.load(f)
                    for k, v in DEFAULT_CONFIG.items():
                        if k not in data:
                            data[k] = v
                    return data
            except Exception as e:
                print(f"Error loading config: {e}")
        return DEFAULT_CONFIG.copy()

    @staticmethod
    def save_config(data):
        try:
            with open(CONFIG_FILE, "w", encoding="utf-8") as f:
                json.dump(data, f, ensure_ascii=False, indent=2)
            return True
        except Exception as e:
            print(f"Error saving config: {e}")
            return False
