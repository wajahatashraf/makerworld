import cloudscraper
import json
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

# ----------------------------------------
# PARENT CATEGORY → FOLDER NAME
# ----------------------------------------
CATEGORY_MAP = {
    900: "3d-printer",
    100: "art",
    500: "education",
    200: "fashion",
    300: "hobby-and-diy",
    400: "household",
    600: "miniatures",
    1000: "props-and-cosplays",
    700: "tools",
    800: "toys-and-games",
    2000: "generative-3d-model",
}

# ----------------------------------------
# SUB-CATEGORIES
# ----------------------------------------
SUB_CATEGORIES = {
    900: {901: "3d-printer-accessories", 902: "3d-printer-parts", 903: "test-models"},
    100: {101: "2d-art", 103: "coin-and-badges", 102: "signs-and-logos", 104: "sculptures", 105: "other-art-models"},
    500: {503: "biology", 505: "chemistry", 501: "engineering", 502: "mathematics",
          504: "physics-and-astronomy", 507: "other-education-models", 506: "geography"},
    200: {201: "bags", 206: "earrings",202: "clothes", 204: "footwear", 203: "glasses",
          208: "jewelry", 207: "other-fashion-models", 205: "rings"},
    300: {301: "electronics", 303: "music", 304: "rc", 305: "robotics", 306: "sport-and-outdoors",
          302: "vehicles", 307: "other-hobby-and-diy"},
    400: {401: "decor", 403: "festivities", 402: "garden", 404: "office", 405: "pets", 406: "other-house-models"},
    600: {602: "architecture", 601: "animals", 603: "creatures", 604: "people", 605: "other-miniatures"},
    1000: {1003: "costumes", 1001: "masks-and-helmets", 1002: "replica-weapon", 1004: "other-props-and-cosplays"},
    700: {705: "gadgets", 703: "hand-tools", 704: "machine-tools", 702: "measure-tools",
          707: "medical-tools", 701: "organizers", 706: "other-tools"},
    800: {802: "board-games", 801: "characters", 803: "outdoor-toys", 804: "puzzles",
          806: "construction-sets", 805: "other-toys-and-games"},
    2000: {2001: "hueforge-lithophane", 2002: "make-my-sign", 2003: "make-my-vase",
           2004: "pixel-puzzle-maker", 2005: "3d-to-relief-sculpture", 2006: "ai-scanner",
           2007: "image-to-keychain", 2008: "make-my-desk-organizer", 2009: "printmon-maker",
           2010: "statue-maker", 2011: "christmas-ornament-maker", 2012: "make-my-lantern"},
}


# ----------------------------------------
# GET _ssgManifest HASH
# ----------------------------------------
def get_ssg_hash():
    url = "https://makerworld.com/en/3d-models"
    scraper = cloudscraper.create_scraper()
    html = scraper.get(url).text
    match = re.search(r'/static/([^/]+)/_ssgManifest\.js', html)
    return match.group(1) if match else None


def fetch_json(url, scraper):
    try:
        r = scraper.get(url)
        return r.json()
    except:
        return None


def fetch_model_detail(model, ssg_hash, scraper, folder):
    model_id = model.get("id")
    slug = model.get("slug")
    if not model_id or not slug:
        return

    detail_url = (
        f"https://makerworld.com/_next/data/{ssg_hash}/en/"
        f"models/{model_id}-{slug}.json?designId={model_id}-{slug}"
    )

    detail_json = fetch_json(detail_url, scraper)
    if not detail_json:
        return

    try:
        design = detail_json["pageProps"]["design"]
        os.makedirs(folder, exist_ok=True)
        with open(f"{folder}/{slug}.json", "w", encoding="utf-8") as f:
            json.dump(design, f, indent=2, ensure_ascii=False)
    except:
        pass


def scrape_batch(category, offset, ssg_hash, scraper, folder, max_threads=2):
    url = f"https://makerworld.com/api/v1/search-service/select/design2?categories={category}&limit=20&offset={offset}"

    api_json = fetch_json(url, scraper)
    if not api_json or "hits" not in api_json or len(api_json["hits"]) == 0:
        return False

    models = api_json["hits"]

    with ThreadPoolExecutor(max_workers=max_threads) as executor:
        futures = [
            executor.submit(fetch_model_detail, model, ssg_hash, scraper, folder)
            for model in models
        ]
        for _ in as_completed(futures):
            pass

    return True

import random
def scrape_category(parent_category, ssg_hash):
    print(f"\n🚀 MAIN CATEGORY: {CATEGORY_MAP[parent_category]}")

    scraper = cloudscraper.create_scraper()

    subs = SUB_CATEGORIES.get(parent_category, {})

    for sub_cat, sub_name in subs.items():
        print(f"\n➡ Sub-category {sub_cat}: {sub_name}")

        folder = f"json_{CATEGORY_MAP[parent_category]}/{sub_name}"
        offset = 0

        while True:
            print(f"scraping Sub-category {sub_cat}: {sub_name} offset {offset}")

            ok = scrape_batch(sub_cat, offset, ssg_hash, scraper, folder)
            sleep_time = random.randint(5, 10)
            print(f"😴 Sleeping {sleep_time} seconds after finishing offset {offset} ({sub_name})")
            time.sleep(sleep_time)
            if not ok:
                break
            offset += 20

        # ----------------------------------------
        # AFTER finishing entire sub-category
        # sleep 5–10 seconds to slow down scraping
        # ----------------------------------------
        sleep_time = random.randint(5, 10)
        print(f"😴 Sleeping {sleep_time} seconds after finishing {sub_cat} ({sub_name})")
        time.sleep(sleep_time)



if __name__ == "__main__":
    ssg_hash = get_ssg_hash()
    print(ssg_hash)
    if not ssg_hash:
        print("Failed to get hash")
        exit()

    for category in CATEGORY_MAP:
        scrape_category(category, ssg_hash)

    print("\n🎉 ALL DONE!")
