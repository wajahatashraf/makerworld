from flask import Flask, render_template, request, abort
import psycopg2
import psycopg2.extras
import math
import json

app = Flask(__name__)

DB_CONFIG = {
    "host": "localhost",
    "dbname": "freelancing",
    "user": "postgres",
    "password": "admin123"
}


def get_db():
    return psycopg2.connect(**DB_CONFIG)


# -----------------------------
# MAIN PAGE
# -----------------------------
@app.route("/")
def home():
    page = int(request.args.get("page", 1))
    limit = 20
    offset = (page - 1) * limit

    conn = get_db()
    cur = conn.cursor(cursor_factory=psycopg2.extras.RealDictCursor)

    cur.execute("SELECT COUNT(*) FROM makerworld_models")
    total_rows = cur.fetchone()["count"]
    total_pages = math.ceil(total_rows / limit)

    cur.execute("""
        SELECT detail_json->'pageProps'->'design' AS design, slug
        FROM makerworld_models
        ORDER BY scraped_at asc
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
        like_count = design.get("likeCount", 0)
        pictures = design.get("designExtension", {}).get("design_pictures", [])
        cover = pictures[0]["url"] if pictures else ""

        # Extract categories
        categories = design.get("categories", [])
        category_names = [cat.get("name", "") for cat in categories]

        # Extract instances info
        instances = design.get("instances", [])
        instances_count = len(instances)
        first_instance_summary = ""
        if instances:
            first_instance = instances[0]
            # Extract summary from first instance
            summary_html = first_instance.get("summary", "")
            # Convert to plain text (remove HTML tags)
            import re
            first_instance_summary = re.sub('<[^<]+?>', '', summary_html)[:150] + "..." if summary_html else ""

        data.append({
            "title": title,
            "slug": slug,
            "cover": cover,
            "download_count": download_count,
            "like_count": like_count,
            "categories": category_names,
            "instances_count": instances_count,
            "first_instance_summary": first_instance_summary
        })

    return render_template("home.html", data=data, page=page, total_pages=total_pages)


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
    description = design.get("description", "")
    pictures = design.get("designExtension", {}).get("design_pictures", [])
    categories = design.get("categories", [])
    instances = design.get("instances", [])

    # Extract design-level stats
    download_count = design.get("downloadCount", 0)
    like_count = design.get("likeCount", 0)
    comment_count = design.get("commentCount", 0)
    collection_count = design.get("collectionCount", 0)

    # Process instances to extract plates info
    processed_instances = []
    for instance in instances:
        instance_data = {
            "id": instance.get("id", ""),
            "title": instance.get("title", ""),
            "cover": instance.get("cover", ""),
            "summary": instance.get("summary", ""),
            "weight": instance.get("weight", 0),
            "needAms": instance.get("needAms", False),
            "pictures": instance.get("pictures", []),
            "createTime": instance.get("createTime", ""),
            "updateTime": instance.get("updateTime", ""),
            "downloadCount": instance.get("downloadCount", 0),
            "printCount": instance.get("printCount", 0),
            "ratingCount": instance.get("ratingCount", 0),
            "materialCnt": instance.get("materialCnt", 0),
            "appCanPrint": instance.get("appCanPrint", False),
            "hasZipStl": instance.get("hasZipStl", False),
            "plates": [],
            "instanceFilaments": instance.get("instanceFilaments", []),
            "compatibility": {},
            "otherCompatibility": [],
            "instanceCreator": instance.get("instanceCreator", {})
        }

        # Extract compatibility info from extention
        extention = instance.get("extention", {})
        model_info = extention.get("modelInfo", {})
        compatibility = model_info.get("compatibility", {})
        instance_data["compatibility"] = {
            "devModelName": compatibility.get("devModelName", ""),
            "devProductName": compatibility.get("devProductName", ""),
            "nozzleDiameter": compatibility.get("nozzleDiameter", "")
        }
        instance_data["otherCompatibility"] = model_info.get("otherCompatibility", [])

        # Extract plates
        plates = model_info.get("plates", [])
        for plate in plates:
            plate_data = {
                "name": plate.get("name", ""),
                "index": plate.get("index", 0),
                "weight": plate.get("weight", 0),
                "prediction": plate.get("prediction", 0),
                "thumbnail": plate.get("thumbnail", {}).get("url", ""),
                "filaments": plate.get("filaments", []),
                "warning": plate.get("warning", "")
            }
            instance_data["plates"].append(plate_data)

        processed_instances.append(instance_data)

    # Optional: prepare thumbnails if available
    for pic in pictures:
        if "thumbnail_url" not in pic:
            pic["thumbnail_url"] = pic["url"]  # fallback

    return render_template(
        "detail.html",
        title=title,
        summary=summary,
        description=description,
        pictures=pictures,
        categories=categories,
        instances=processed_instances,
        download_count=download_count,
        like_count=like_count,
        comment_count=comment_count,
        collection_count=collection_count
    )


if __name__ == "__main__":
    app.run(debug=True)