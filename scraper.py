import json
import time
import psycopg2
import undetected_chromedriver as uc
import re


# ----------------------------------------
#  DATABASE CONNECTION
# ----------------------------------------
def db_connect():
    return psycopg2.connect(
        host="localhost",
        user="postgres",
        password="admin123",
        database="freelancing",
        port=5432
    )

def create_table():
    conn = db_connect()
    cur = conn.cursor()
    cur.execute("""
        CREATE TABLE IF NOT EXISTS makerworld_models (
            id BIGINT PRIMARY KEY,
            slug TEXT,
            detail_json JSONB,
            scraped_at TIMESTAMP DEFAULT NOW()
        )
    """)
    conn.commit()
    conn.close()


def save_model_to_db(model_id, slug, json_data):
    conn = db_connect()
    cur = conn.cursor()

    # Try to find existing row by id or slug
    cur.execute("SELECT id FROM makerworld_models WHERE id = %s OR slug = %s", (model_id, slug))
    result = cur.fetchone()

    if result:
        existing_id = result[0]
        # Update row
        cur.execute("""
            UPDATE makerworld_models
            SET id = %s,
                slug = %s,
                detail_json = %s,
                scraped_at = NOW()
            WHERE id = %s OR slug = %s
        """, (model_id, slug, json.dumps(json_data), existing_id, slug))
        print(f"   🔄 Updated existing model (id={existing_id}, slug={slug})")
    else:
        # Insert new row
        cur.execute("""
            INSERT INTO makerworld_models (id, slug, detail_json)
            VALUES (%s, %s, %s)
        """, (model_id, slug, json.dumps(json_data)))
        print(f"   💾 Inserted new model (id={model_id}, slug={slug})")

    conn.commit()
    conn.close()


# ----------------------------------------
#  BROWSER OPTIONS
# ----------------------------------------
def make_options():
    opts = uc.ChromeOptions()
    user_agent = (
        "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
        "AppleWebKit/537.36 (KHTML, like Gecko) "
        "Chrome/120.0.0.0 Safari/537.36"
    )
    opts.add_argument(f"--user-agent={user_agent}")
    opts.add_argument("--lang=en-US,en")
    opts.add_argument("--start-maximized")
    opts.add_argument("--disable-blink-features=AutomationControlled")
    opts.add_argument("--disable-infobars")
    opts.add_argument("--no-sandbox")
    opts.add_argument("--disable-dev-shm-usage")
    opts.add_argument("--use-fake-ui-for-media-stream")
    opts.add_argument("--allow-file-access-from-files")
    opts.add_argument("--autoplay-policy=no-user-gesture-required")
    opts.add_argument("--enable-experimental-web-platform-features")
    opts.add_argument("--headless=new")
    prefs = {"profile.managed_default_content_settings.images": 2}  # disable images
    opts.add_experimental_option("prefs", prefs)
    return opts


# ----------------------------------------
#  GET DYNAMIC HASH
# ----------------------------------------
def get_ssg_hash(driver):
    MAIN_URL = "https://makerworld.com/en/3d-models"
    driver.get(MAIN_URL)
    time.sleep(3)

    scripts = driver.find_elements("tag name", "script")
    for s in scripts:
        src = s.get_attribute("src")
        if src and "_ssgManifest.js" in src:
            match = re.search(r'/static/([^/]+)/_ssgManifest\.js', src)
            if match:
                return match.group(1)

    return None


# ----------------------------------------
#  SCRAPE 1 BATCH (20 MODELS)
# ----------------------------------------
def scrape_batch(offset):
    print(f"\n🚀 Starting batch offset = {offset}")

    # Launch new browser each batch
    driver = uc.Chrome(options=make_options())
    time.sleep(1)

    # ---- 1. Get dynamic hash ----
    print("🌐 Getting dynamic hash...")
    ssg_hash = get_ssg_hash(driver)
    if not ssg_hash:
        print("❌ ERROR: Could not find hash, skipping batch.")
        driver.quit()
        return False

    print(f"✅ Hash found: {ssg_hash}")

    # ---- 2. Call API ----
    API_URL = (
        "https://makerworld.com/api/v1/search-service/select/design2"
        f"?categories=&designCreateSince=7&orderBy=hotScore&limit=20&offset={offset}"
    )

    print("🌐 Opening API URL:")
    print(API_URL)

    driver.get(API_URL)
    time.sleep(2)

    body_text = driver.find_element("tag name", "body").text

    try:
        api_json = json.loads(body_text)
    except:
        print("❌ API failed (Cloudflare or no more data). Ending.")
        driver.quit()
        return False

    if "hits" not in api_json or len(api_json["hits"]) == 0:
        print("🎉 No more data to scrape. Finished.")
        driver.quit()
        return False

    models = api_json["hits"]
    print(f"📦 Got {len(models)} models in this batch.")

    # ---- 3. Loop all 20 models ----
    for m in models:
        design_id = m.get("id")
        slug = m.get("slug")

        if not design_id or not slug:
            print("⚠ Skipping model with invalid id/slug")
            continue

        detail_url = (
            f"https://makerworld.com/_next/data/{ssg_hash}/en/"
            f"models/{design_id}-{slug}.json?designId={design_id}-{slug}"
        )

        print(f"\n➡ Fetching detail JSON: {detail_url}")
        driver.get(detail_url)
        time.sleep(2)

        detail_text = driver.find_element("tag name", "body").text

        try:
            detail_json = json.loads(detail_text)
            print("   ✔ Detail JSON loaded")
        except:
            print("   ❌ Could not parse detail JSON")
            continue

        # Save to DB
        save_model_to_db(design_id, slug, detail_json)
        print(f"   💾 Saved model {design_id} to DB")

    # Close browser for this batch
    driver.quit()
    print("🛑 Browser closed for this batch")

    return True


# ----------------------------------------
#  MAIN SCRIPT
# ----------------------------------------
if __name__ == "__main__":
    create_table()   # Ensure table exists

    offset = 0
    while True:
        success = scrape_batch(offset)
        if not success:
            break

        offset += 20  # next batch

    print("\n🎉 ALL DONE. SCRAPING COMPLETED.")
