from flask import Flask, render_template, request, abort
import psycopg2
import psycopg2.extras
import math
import json
from datetime import datetime, timezone, timedelta
import pytz

app = Flask(__name__)

DB_CONFIG = {
    "host": "localhost",
    "dbname": "scraper",
    "user": "postgres",
    "password": "admin123"
}


def get_db():
    return psycopg2.connect(**DB_CONFIG)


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


def calculate_metrics(design, scraped_at):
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

            # Use scraped_at if available, otherwise current time
            if scraped_at:
                if isinstance(scraped_at, str):
                    current_date = datetime.fromisoformat(scraped_at.replace('Z', '+00:00'))
                else:
                    current_date = scraped_at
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


def get_all_categories_and_tags(conn):
    """Get all unique categories and tags from database"""
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # Get all categories using a different approach
    cur.execute("""
        WITH categories_data AS (
            SELECT 
                jsonb_array_elements(detail_json->'pageProps'->'design'->'categories')->>'name' as category
            FROM makerworld_models
        )
        SELECT DISTINCT category 
        FROM categories_data 
        WHERE category IS NOT NULL AND category != ''
        ORDER BY category
    """)
    all_categories = [row["category"] for row in cur.fetchall()]

    # Get all tags using a different approach
    cur.execute("""
        WITH tags_data AS (
            SELECT 
                jsonb_array_elements_text(detail_json->'pageProps'->'design'->'tags') as tag
            FROM makerworld_models
        )
        SELECT DISTINCT tag 
        FROM tags_data 
        WHERE tag IS NOT NULL AND tag != ''
        ORDER BY tag
    """)
    all_tags = [row["tag"] for row in cur.fetchall()]

    return all_categories, all_tags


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

    conn = get_db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    # Build WHERE clause based on filters
    where_conditions = []
    params = []

    # Minimum downloads filter
    if min_downloads and min_downloads != "0":
        where_conditions.append("(detail_json->'pageProps'->'design'->>'downloadCount')::int >= %s")
        params.append(int(min_downloads))

    # Minimum likes filter
    if min_likes and min_likes != "0":
        where_conditions.append("(detail_json->'pageProps'->'design'->>'likeCount')::int >= %s")
        params.append(int(min_likes))

    # Minimum comments filter
    if min_comments and min_comments != "0":
        where_conditions.append("(detail_json->'pageProps'->'design'->>'commentCount')::int >= %s")
        params.append(int(min_comments))

    # Minimum collections filter
    if min_collections and min_collections != "0":
        where_conditions.append("(detail_json->'pageProps'->'design'->>'collectionCount')::int >= %s")
        params.append(int(min_collections))

    # Category filter - using JSON containment operator
    if category_filter:
        where_conditions.append("detail_json->'pageProps'->'design'->'categories' @> %s::jsonb")
        params.append(json.dumps([{"name": category_filter}]))

    # Tag filter - using JSON containment operator for arrays
    if tag_filter:
        # Check if the tag exists in the tags array
        where_conditions.append("detail_json->'pageProps'->'design'->'tags' @> %s::jsonb")
        params.append(json.dumps([tag_filter]))

    # Calculate date for max_age_days filter
    if max_age_days and max_age_days != "":
        try:
            max_age_date = (datetime.now(timezone.utc) - timedelta(days=int(max_age_days))).isoformat()
            where_conditions.append("detail_json->'pageProps'->'design'->>'createTime' >= %s")
            params.append(max_age_date)
        except:
            pass

    # Date range filter (between two dates)
    if start_date and end_date:
        try:
            # Convert dates to ISO format for comparison
            start_iso = datetime.strptime(start_date, "%Y-%m-%d").isoformat() + "T00:00:00"
            end_iso = datetime.strptime(end_date, "%Y-%m-%d").isoformat() + "T23:59:59"

            where_conditions.append("detail_json->'pageProps'->'design'->>'createTime' >= %s")
            params.append(start_iso)
            where_conditions.append("detail_json->'pageProps'->'design'->>'createTime' <= %s")
            params.append(end_iso)
        except Exception as e:
            print(f"Error processing date range: {e}")

    # Build the base query
    base_query = """
        SELECT id,
            detail_json->'pageProps'->'design' AS design,
            slug,
            scraped_at
        FROM makerworld_models
    """

    # Add WHERE clause if filters exist
    if where_conditions:
        base_query += " WHERE " + " AND ".join(where_conditions)

    # Count total rows - simpler approach
    count_query = "SELECT COUNT(*) as count FROM makerworld_models"
    if where_conditions:
        count_query += " WHERE " + " AND ".join(where_conditions)

    cur.execute(count_query, params)
    result = cur.fetchone()
    total_rows = result["count"] if result and "count" in result else 0
    total_pages = math.ceil(total_rows / limit) if total_rows > 0 else 1

    # Build the main query with pagination
    main_query = base_query + " ORDER BY (detail_json->'pageProps'->'design'->>'downloadCount')::int DESC LIMIT %s OFFSET %s"
    main_params = params.copy()
    main_params.extend([limit, offset])

    # Execute main query
    cur.execute(main_query, main_params)
    rows = cur.fetchall()

    # Process results
    data = []
    for row in rows:
        design = row["design"]
        slug = row["slug"]
        scraped_at = row["scraped_at"]

        if not design:
            continue
        if isinstance(design, str):
            design = json.loads(design)

        # Extract basic info
        db_id = row["id"]
        title = design.get("title", "No Title")
        download_count = design.get("downloadCount", 0)
        like_count = design.get("likeCount", 0)
        comment_count = design.get("commentCount", 0)
        collection_count = design.get("collectionCount", 0)
        print_count = design.get("printCount", 0)
        create_time = design.get("createTime", design.get("publishTime", ""))
        model_id = design.get("modelId", "")

        # Get designer info
        designer = get_designer_info(design)

        # Get categories and tags
        cat_tags = extract_categories_and_tags(design)

        # Calculate metrics
        metrics = calculate_metrics(design, scraped_at)

        # Get cover image
        cover_url = design.get("coverUrl", "")
        if not cover_url:
            pictures = design.get("designExtension", {}).get("design_pictures", [])
            cover_url = pictures[0]["url"] if pictures else ""

        # Build model URL
        model_url = f"https://makerworld.com/en/models/{db_id}-{slug}" if slug and db_id else "#"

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
            "age_days": metrics["age_days"],
            "categories": cat_tags["categories"],
            "tags": cat_tags["tags"],
            "designer_name": designer["name"],
            "designer_handle": designer["handle"],
            "designer_level": designer["level"],
            "create_time": create_time,
            "release_date": create_time.split("T")[0] if create_time else ""
        })

    # Get unique categories and tags for filter dropdowns
    all_categories, all_tags = get_all_categories_and_tags(conn)
    conn.close()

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
    conn = get_db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("""
        SELECT detail_json->'pageProps'->'design' AS design
        FROM makerworld_models
        WHERE slug=%s
        LIMIT 1
    """, (slug,))

    row = cur.fetchone()
    conn.close()

    if not row or not row["design"]:
        abort(404)

    design = row["design"]
    if isinstance(design, str):
        design = json.loads(design)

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

    conn = get_db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("SELECT COUNT(*) as count FROM makerworld_models")
    total_rows = cur.fetchone()["count"]
    total_pages = math.ceil(total_rows / limit)

    cur.execute("""
        SELECT detail_json->'pageProps'->'design' AS design, slug
        FROM makerworld_models
        ORDER BY scraped_at DESC
        LIMIT %s OFFSET %s
    """, (limit, offset))

    rows = cur.fetchall()
    conn.close()

    data = []
    for row in rows:
        design = row["design"]
        slug = row["slug"]
        if not design:
            continue
        if isinstance(design, str):
            design = json.loads(design)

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
            "model_url": f"https://makerworld.com/en/models/{slug}" if slug else "#"
        })

    return render_template("home.html", data=data, page=page, total_pages=total_pages)


if __name__ == "__main__":
    app.run(debug=True, port=5001)