from flask import Flask, render_template, request, abort
import math
from datetime import datetime, timezone, timedelta
import time
import glob
import cloudscraper
import json
import os
import re
from concurrent.futures import ThreadPoolExecutor, as_completed
from flask import Response
import threading
import queue
import os
from playwright.sync_api import sync_playwright
import re
import json
import os
import time
from concurrent.futures import ThreadPoolExecutor, as_completed

app = Flask(__name__)

# Configuration
JSON_FOLDER = "json_sep"  # Folder containing JSON files


# -----------------------------
# HELPER FUNCTIONS
# -----------------------------
def extract_categories_and_tags(design):
    """Extract all categories and tags from design"""
    categories = design.get("categories", [])
    tags = design.get("tags", [])

    category_names = [cat.get("name", "").strip() for cat in categories if cat.get("name", "").strip()]
    tags_list = [tag.strip() for tag in tags if tag.strip()]

    return {
        "categories": list(set(category_names)),  # Remove duplicates
        "tags": list(set(tags_list))  # Remove duplicates
    }


def get_designer_info(design):
    """Extract designer/creator information"""
    creator = design.get("designCreator", {})
    return {
        "name": creator.get("name", ""),
        "uid": creator.get("uid", ""),
        "level": creator.get("level", 0),
        "avatar": creator.get("avatar", ""),
        "handle": creator.get("handle", ""),
        "fanCount": creator.get("fanCount", 0)
    }


def calculate_metrics(design, current_date=None):
    """Calculate age and download rates"""
    create_time_str = design.get("createTime", design.get("publishTime", ""))
    download_count = design.get("downloadCount", 0)
    like_count = design.get("likeCount", 0)

    age_days = 0

    if create_time_str:
        try:
            # Parse create time and ensure it's offset-aware
            create_time_str = create_time_str.replace('Z', '+00:00')
            create_date = datetime.fromisoformat(create_time_str)

            # Ensure create_date is timezone-aware (UTC)
            if create_date.tzinfo is None:
                create_date = create_date.replace(tzinfo=timezone.utc)
            else:
                create_date = create_date.astimezone(timezone.utc)

            # Use provided current_date or current time
            if current_date:
                if isinstance(current_date, str):
                    current_date = datetime.fromisoformat(current_date.replace('Z', '+00:00'))
            else:
                current_date = datetime.now(timezone.utc)

            # Ensure current_date is timezone-aware
            if current_date.tzinfo is None:
                current_date = current_date.replace(tzinfo=timezone.utc)
            else:
                current_date = current_date.astimezone(timezone.utc)

            # Calculate age in days
            age_days = (current_date - create_date).days

        except Exception as e:
            print(f"Error calculating metrics: {e}")

    return {
        "age_days": max(0, age_days),
    }


def get_all_categories_and_tags():
    """Get all unique categories and tags from all JSON files"""
    all_categories = set()
    all_tags = set()

    # Get all JSON files in the folder
    json_files = glob.glob(os.path.join(JSON_FOLDER, "*.json"))

    for json_file in json_files:
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)

                # Extract categories
                categories = data.get("categories", [])
                for cat in categories:
                    cat_name = cat.get("name", "").strip()
                    if cat_name:
                        all_categories.add(cat_name)

                # Extract tags
                tags = data.get("tags", [])
                for tag in tags:
                    tag_name = tag.strip() if isinstance(tag, str) else ""
                    if tag_name:
                        all_tags.add(tag_name)

        except Exception as e:
            print(f"Error reading {json_file}: {e}")

    return sorted(list(all_categories)), sorted(list(all_tags))


def load_all_models():
    """Load all models from JSON files"""
    all_models = []
    json_files = glob.glob(os.path.join(JSON_FOLDER, "*.json"))

    for json_file in json_files:
        try:
            with open(json_file, 'r', encoding='utf-8') as f:
                data = json.load(f)
                # Use filename without extension as slug
                slug = os.path.splitext(os.path.basename(json_file))[0]

                # Calculate current metrics
                metrics = calculate_metrics(data, datetime.now(timezone.utc))

                all_models.append({
                    "data": data,
                    "slug": slug,
                    "age_days": metrics["age_days"]
                })

        except Exception as e:
            print(f"Error loading {json_file}: {e}")

    return all_models


# -----------------------------
# ANALYSIS PAGE WITH FILTERS
# -----------------------------
@app.route("/analysis")
def analysis():
    # Get filter parameters from request
    page = int(request.args.get("page", 1))
    limit = 20
    offset = (page - 1) * limit

    # Get filter values with defaults
    min_downloads = request.args.get("min_downloads", "0")
    min_likes = request.args.get("min_likes", "0")
    min_comments = request.args.get("min_comments", "0")
    min_collections = request.args.get("min_collections", "0")
    max_age_days = request.args.get("max_age_days", "")

    # Date range filters
    start_date = request.args.get("start_date", "")
    end_date = request.args.get("end_date", "")

    category_filter = request.args.get("category", "")
    tag_filter = request.args.get("tag", "")

    # Load all models
    all_models_data = load_all_models()

    # Filter models based on criteria
    filtered_models = []

    for model_info in all_models_data:
        design = model_info["data"]

        # Apply filters
        include = True

        # Minimum downloads filter
        if min_downloads and min_downloads != "0":
            if design.get("downloadCount", 0) < int(min_downloads):
                include = False

        # Minimum likes filter
        if include and min_likes and min_likes != "0":
            if design.get("likeCount", 0) < int(min_likes):
                include = False

        # Minimum comments filter
        if include and min_comments and min_comments != "0":
            if design.get("commentCount", 0) < int(min_comments):
                include = False

        # Minimum collections filter
        if include and min_collections and min_collections != "0":
            if design.get("collectionCount", 0) < int(min_collections):
                include = False

        # Maximum age filter
        if include and max_age_days and max_age_days != "":
            if model_info["age_days"] > int(max_age_days):
                include = False

        # Category filter
        if include and category_filter:
            categories = [cat.get("name", "").strip() for cat in design.get("categories", [])]
            if category_filter not in categories:
                include = False

        # Tag filter
        if include and tag_filter:
            tags = [tag.strip() if isinstance(tag, str) else "" for tag in design.get("tags", [])]
            if tag_filter not in tags:
                include = False

        # Date range filter
        if include and start_date and end_date:
            try:
                create_time = design.get("createTime", design.get("publishTime", ""))
                if create_time:
                    # Parse create time
                    create_time_str = create_time.replace('Z', '+00:00')
                    create_date = datetime.fromisoformat(create_time_str)

                    # Parse filter dates
                    start_dt = datetime.strptime(start_date, "%Y-%m-%d")
                    end_dt = datetime.strptime(end_date, "%Y-%m-%d")

                    # Check if create date is within range
                    create_date_only = create_date.date()
                    if not (start_dt.date() <= create_date_only <= end_dt.date()):
                        include = False
            except:
                include = False

        if include:
            filtered_models.append(model_info)

    # Sort by download count (descending)
    filtered_models.sort(key=lambda x: x["data"].get("downloadCount", 0), reverse=True)

    # Apply pagination
    total_rows = len(filtered_models)
    total_pages = math.ceil(total_rows / limit) if total_rows > 0 else 1

    # Get slice for current page
    start_idx = offset
    end_idx = offset + limit
    paginated_models = filtered_models[start_idx:end_idx]

    # Process results for template
    data = []
    for model_info in paginated_models:
        design = model_info["data"]
        slug = model_info["slug"]

        # Extract basic info
        title = design.get("title", "No Title")
        download_count = design.get("downloadCount", 0)
        like_count = design.get("likeCount", 0)
        comment_count = design.get("commentCount", 0)
        collection_count = design.get("collectionCount", 0)
        print_count = design.get("printCount", 0)
        create_time = design.get("createTime", design.get("publishTime", ""))
        model_id = design.get("modelId", "")

        # Use id field as db_id
        db_id = design.get("id", "")

        # Get designer info
        designer = get_designer_info(design)

        # Get categories and tags
        cat_tags = extract_categories_and_tags(design)

        # Get cover image
        cover_url = design.get("coverUrl", "")
        if not cover_url:
            pictures = design.get("designExtension", {}).get("design_pictures", [])
            cover_url = pictures[0]["url"] if pictures else ""

        # Build model URL
        model_url = f"https://makerworld.com/en/models/{db_id}-{slug}" if slug else "#"

        data.append({
            "id": db_id,
            "title": title,
            "slug": slug,
            "model_id": model_id,
            "model_url": model_url,
            "cover": cover_url,
            "download_count": download_count,
            "like_count": like_count,
            "comment_count": comment_count,
            "collection_count": collection_count,
            "print_count": print_count,
            "age_days": model_info["age_days"],
            "categories": cat_tags["categories"],
            "tags": cat_tags["tags"],
            "designer_name": designer["name"],
            "designer_handle": designer["handle"],
            "designer_level": designer["level"],
            "create_time": create_time,
            "release_date": create_time.split("T")[0] if create_time else ""
        })

    # Get unique categories and tags for filter dropdowns
    all_categories, all_tags = get_all_categories_and_tags()

    # Pass filter values back to template
    filter_values = {
        "min_downloads": min_downloads,
        "min_likes": min_likes,
        "min_comments": min_comments,
        "min_collections": min_collections,
        "max_age_days": max_age_days,
        "start_date": start_date,
        "end_date": end_date,
        "category": category_filter,
        "tag": tag_filter
    }

    return render_template("analysis.html",
                           data=data,
                           page=page,
                           total_pages=total_pages,
                           filters=filter_values,
                           all_categories=all_categories,
                           all_tags=all_tags)


# -----------------------------
# DETAIL PAGE
# -----------------------------
@app.route("/model/<slug>")
def model_detail(slug):
    json_file = os.path.join(JSON_FOLDER, f"{slug}.json")

    if not os.path.exists(json_file):
        abort(404)

    try:
        with open(json_file, 'r', encoding='utf-8') as f:
            design = json.load(f)
    except Exception as e:
        print(f"Error loading {json_file}: {e}")
        abort(404)

    title = design.get("title", "No Title")
    summary = design.get("summary", "")
    pictures = design.get("designExtension", {}).get("design_pictures", [])
    categories = design.get("categories", [])
    instances = design.get("instances", [])
    tags = design.get("tags", [])

    # Extract design-level stats
    download_count = design.get("downloadCount", 0)
    like_count = design.get("likeCount", 0)
    comment_count = design.get("commentCount", 0)
    collection_count = design.get("collectionCount", 0)
    print_count = design.get("printCount", 0)
    create_time = design.get("createTime", "")
    model_id = design.get("modelId", "")

    # Get designer info
    designer = get_designer_info(design)

    # Calculate metrics
    metrics = calculate_metrics(design, None)

    return render_template(
        "detail.html",
        title=title,
        summary=summary,
        pictures=pictures,
        categories=categories,
        tags=tags,
        instances=instances,
        download_count=download_count,
        like_count=like_count,
        comment_count=comment_count,
        collection_count=collection_count,
        print_count=print_count,
        model_id=model_id,
        designer=designer,
        age_days=metrics["age_days"],
        create_time=create_time
    )


# -----------------------------
# MAIN PAGE (Simple List)
# -----------------------------
@app.route("/")
def home():
    page = int(request.args.get("page", 1))
    limit = 20
    offset = (page - 1) * limit

    # Load all models
    all_models_data = load_all_models()

    # Sort by creation date (newest first)
    all_models_data.sort(key=lambda x: x["data"].get("createTime", ""), reverse=True)

    # Apply pagination
    total_rows = len(all_models_data)
    total_pages = math.ceil(total_rows / limit) if total_rows > 0 else 1

    # Get slice for current page
    start_idx = offset
    end_idx = offset + limit
    paginated_models = all_models_data[start_idx:end_idx]

    data = []
    for model_info in paginated_models:
        design = model_info["data"]
        slug = model_info["slug"]
        model_id = design.get("id", "")

        title = design.get("title", "No Title")
        download_count = design.get("downloadCount", 0)

        # Get cover image
        cover_url = design.get("coverUrl", "")
        if not cover_url:
            pictures = design.get("designExtension", {}).get("design_pictures", [])
            cover_url = pictures[0]["url"] if pictures else ""

        data.append({
            "title": title,
            "slug": slug,
            "cover": cover_url,
            "download_count": download_count,
            "model_url": f"https://makerworld.com/en/models/{model_id}-{slug}" if slug else "#"
        })

    return render_template("home.html", data=data, page=page, total_pages=total_pages)

# ----------------------------
# Make Playwright browser options (headless + stealth)
# ----------------------------
def make_playwright_options():
    return {
        "headless": True,  # run headless
        "args": [
            "--disable-blink-features=AutomationControlled",
            "--disable-infobars",
            "--no-sandbox",
            "--disable-dev-shm-usage",
            "--use-fake-ui-for-media-stream",
            "--allow-file-access-from-files",
            "--autoplay-policy=no-user-gesture-required",
            "--enable-experimental-web-platform-features",
        ],
        "ignore_default_args": ["--enable-automation"],  # hide automation
    }


# -----------------------------
# SCAPER
# -----------------------------
def get_ssg_hash_playwright():
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**make_playwright_options())
            page = browser.new_page(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                                               "Chrome/120.0.0.0 Safari/537.36")

            page.goto("https://makerworld.com/en/3d-models", timeout=15000)
            # Wait for the _ssgManifest script to load
            scripts = page.query_selector_all("script[src*='_ssgManifest.js']")
            for s in scripts:
                src = s.get_attribute("src")
                if src:
                    match = re.search(r'/static/([^/]+)/_ssgManifest\.js', src)
                    if match:
                        return match.group(1)

            browser.close()
            return None
    except Exception as e:
        log(f"❌ Error getting SSG hash: {e}")
        return None


# ----------------------------------------
#  FETCH API JSON
# ----------------------------------------
def fetch_json(url, scraper):
    try:
        r = scraper.get(url)
        return r.json()
    except Exception as e:
        print(f"❌ Failed to fetch JSON from {url}: {e}")
        return None


# ----------------------------------------
#  FETCH DETAIL JSON FOR 1 MODEL
# ----------------------------------------
def fetch_model_detail(model, ssg_hash):
    model_id = model.get("id")
    slug = model.get("slug")
    if not model_id or not slug:
        return

    url = f"https://makerworld.com/_next/data/{ssg_hash}/en/models/{model_id}-{slug}.json?designId={model_id}-{slug}"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**make_playwright_options())
            page = browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )

            # Block images for faster loading
            page.route("**/*", lambda route: route.abort()
            if route.request.resource_type == "image"
            else route.continue_())

            page.goto(url, timeout=10000)
            content = page.inner_text("body")

            if content:
                detail_json = json.loads(content)
                design = detail_json.get("pageProps", {}).get("design")

                if design:
                    os.makedirs("json_sep", exist_ok=True)
                    with open(f"json_sep/{slug}.json", "w", encoding="utf-8") as f:
                        json.dump(design, f, indent=2, ensure_ascii=False)
                    #log(f"💾 Saved {slug}")

            browser.close()
    except Exception as e:
        log(f"❌ Failed to fetch {slug}: {e}")

# ----------------------------------------
#  GET TOTAL MODELS COUNT
# ----------------------------------------
def get_total_models_category(category):
    """Fetch total number of models for a specific category using Playwright"""
    url = f"https://makerworld.com/api/v1/search-service/select/design2?categories={category}&limit=0&offset=0"

    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**make_playwright_options())
            page = browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )

            page.route("**/*", lambda route: route.abort()
                       if route.request.resource_type == "image"
                       else route.continue_())

            page.goto(url, timeout=10000)
            content = page.inner_text("body")
            browser.close()

            data = json.loads(content)

            if "total" in data:
                total = data["total"]
                log(f"📊 Category {category} total: {total}")
                return total

            log(f"⚠️ No 'total' field found for category {category}")
            return 0

    except Exception as e:
        log(f"❌ Failed to get total models for category {category}: {e}")
        return 0



# ----------------------------------------
#  SCRAPE 1 BATCH (20 MODELS) WITH THREADING
# ----------------------------------------
def scrape_batch_playwright_offset(api_url, ssg_hash, offset, max_threads=20):
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**make_playwright_options())
            page = browser.new_page(
                user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36"
            )

            page.route("**/*", lambda route: route.abort()
            if route.request.resource_type == "image"
            else route.continue_())

            page.goto(api_url, timeout=10000)
            content = page.inner_text("body")
            browser.close()

            if not content:
                return False

            data = json.loads(content)
            if "hits" not in data or len(data["hits"]) == 0:
                return False

            models = data["hits"]
            log(f"📦 Got {len(models)} models in batch (offset: {offset})")

            # Parallel detail fetch
            with ThreadPoolExecutor(max_workers=max_threads) as executor:
                futures = [
                    executor.submit(fetch_model_detail, model, ssg_hash)
                    for model in models
                ]

                for future in as_completed(futures):
                    try:
                        future.result(timeout=30)
                    except Exception as e:
                        log(f"❌ Error fetching details: {e}")

            return True

    except Exception as e:
        log(f"❌ Batch failed (offset {offset}): {e}")
        return False


# -----------------------------
# SCRAPER LOG QUEUE (LIVE LOGS)
# -----------------------------
log_queue = queue.Queue()
scraping_running = False
total_models = 0  # Global variable to store total models
models_processed = 0  # Global variable to track processed models


def log(msg):
    """Push logs to the queue + print on terminal"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    entry = f"[{timestamp}] {msg}"
    print(entry)
    log_queue.put(entry)


# -----------------------------
# STREAM LIVE LOGS TO FRONTEND
# -----------------------------
@app.route("/scrape-stream")
def scrape_stream():
    def generate():
        while True:
            msg = log_queue.get()
            yield f"data: {msg}\n\n"

    return Response(generate(), mimetype="text/event-stream")


# ======================================================
#        🔥  SCRAPER RUNNER (YOUR CODE WRAPPED)  🔥
# ======================================================

CATEGORIES = [900, 100, 500, 200, 300, 400, 600, 1000, 700, 800, 2000]


def scraper_thread():
    global scraping_running, total_models, models_processed
    scraping_running = True
    models_processed = 0

    log("🔥 Starting multi-category scraper...")

    for category in CATEGORIES:
        if not scraping_running:
            break

        log("========================================")
        log(f"🟦 CATEGORY: {category}")
        log("========================================")

        # Sleep 5 seconds before each new category
        time.sleep(5)

        # Fetch new SSG hash FIRST
        log("Getting dynamic hash for new category...")
        ssg_hash = get_ssg_hash_playwright()
        if not ssg_hash:
            log("❌ Could not find _ssgManifest hash. Skipping category.")
            continue

        log(f"✅ Hash found: {ssg_hash}")

        # Now fetch total models for this category
        total_models = get_total_models_category(category)
        if total_models == 0:
            log(f"❌ No models found for category {category}. Skipping.")
            continue

        log(f"📊 Total models in category {category}: {total_models}")

        offset = 0
        batch_size = 20

        while scraping_running and offset < total_models:
            api_url = (
                "https://makerworld.com/api/v1/search-service/select/design2"
                f"?categories={category}&limit=20&offset={offset}"
            )

            log(f"📦 Fetching category {category}, offset {offset}")

            ok = scrape_batch_playwright_offset(api_url, ssg_hash, offset)

            if not ok:
                log(f"❌ Failed batch at offset {offset}. Breaking.")
                break

            offset += batch_size
            models_processed += 20

            progress = min(100, (offset / total_models) * 100)
            log(f"✅ Batch OK. Category progress: {progress:.1f}%")

            time.sleep(1)

        log(f"🏁 Finished category {category}")
        log("----------------------------------------")

    log("🎉 ALL CATEGORIES COMPLETED!")
    scraping_running = False



# ======================================================
#             💥  SCRAPE ENDPOINT  💥
# ======================================================
@app.route("/scrape", methods=["GET", "POST"])
def scrape():
    global scraping_running

    if request.method == "POST":
        if not scraping_running:
            log("⚡ Starting scraper...")
            t = threading.Thread(target=scraper_thread)
            t.start()
        else:
            log("⚠️ Scraper is already running!")

        return render_template("scrape.html", running=True)

    return render_template("scrape.html", running=scraping_running)


# ======================================================
#             🛑  STOP ENDPOINT  🛑
# ======================================================
@app.route("/stop", methods=["POST"])
def stop_scraper():
    global scraping_running
    scraping_running = False
    log("🛑 Scraper stop requested by user")
    return {"status": "success", "message": "Scraper stop requested"}


# ======================================================
#             📊  GET STATS ENDPOINT  📊
# ======================================================
@app.route("/scrape-stats")
def get_scrape_stats():
    global total_models, models_processed, scraping_running

    # Count existing JSON files
    json_files = glob.glob(os.path.join(JSON_FOLDER, "*.json"))
    existing_files = len(json_files)

    progress = 0
    if total_models > 0:
        progress = min(100, (models_processed / total_models) * 100)

    return {
        "running": scraping_running,
        "total_models": total_models,
        "models_processed": models_processed,
        "existing_files": existing_files,
        "progress": progress
    }


if __name__ == "__main__":
    # Create JSON folder if it doesn't exist
    if not os.path.exists(JSON_FOLDER):
        os.makedirs(JSON_FOLDER)
        print(f"Created {JSON_FOLDER} folder. Please add your JSON files there.")

    port = int(os.environ.get("PORT", 5000))
    app.run(host="0.0.0.0", port=port)