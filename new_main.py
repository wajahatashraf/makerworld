from flask import Flask, render_template, request, abort, jsonify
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

# Main categories mapping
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

# Sub-categories mapping
SUB_CATEGORIES = {
    900: {901: "3d-printer-accessories", 902: "3d-printer-parts", 903: "test-models"},
    100: {101: "2d-art", 103: "coin-and-badges", 102: "signs-and-logos", 104: "sculptures", 105: "other-art-models"},
    500: {503: "biology", 505: "chemistry", 501: "engineering", 502: "mathematics",
          504: "physics-and-astronomy", 507: "other-education-models", 506: "geography"},
    200: {201: "bags", 206: "earrings", 202: "clothes", 204: "footwear", 203: "glasses",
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

# Build folder structure based on category map
CATEGORY_FOLDERS = {cat_name: f"json_{cat_name}" for cat_name in CATEGORY_MAP.values()}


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


def get_all_tags(selected_main_category=None, selected_sub_category=None):
    """Get all unique tags from JSON files"""
    all_tags = set()

    # If both main and sub category are selected
    if selected_main_category and selected_sub_category:
        # Find the main category folder
        main_folder = CATEGORY_FOLDERS.get(selected_main_category)
        if not main_folder or not os.path.exists(main_folder):
            return []

        # Find the sub-category folder within the main folder
        sub_category_folder = None
        for folder_name in os.listdir(main_folder):
            if os.path.isdir(os.path.join(main_folder, folder_name)) and folder_name == selected_sub_category:
                sub_category_folder = os.path.join(main_folder, folder_name)
                break

        if not sub_category_folder:
            return []

        folders_to_scan = [sub_category_folder]

    # If only main category is selected
    elif selected_main_category:
        main_folder = CATEGORY_FOLDERS.get(selected_main_category)
        if not main_folder or not os.path.exists(main_folder):
            return []

        # Scan all sub-folders in the main category
        folders_to_scan = []
        for folder_name in os.listdir(main_folder):
            folder_path = os.path.join(main_folder, folder_name)
            if os.path.isdir(folder_path):
                folders_to_scan.append(folder_path)

    # If no category is selected, scan all
    else:
        folders_to_scan = []
        for folder in CATEGORY_FOLDERS.values():
            if os.path.exists(folder):
                # Include the main folder and all its subfolders
                folders_to_scan.append(folder)
                for subfolder in os.listdir(folder):
                    subfolder_path = os.path.join(folder, subfolder)
                    if os.path.isdir(subfolder_path):
                        folders_to_scan.append(subfolder_path)

    for folder in folders_to_scan:
        # Get all JSON files in the folder (including nested ones)
        json_files = []
        for root, dirs, files in os.walk(folder):
            for file in files:
                if file.endswith('.json'):
                    json_files.append(os.path.join(root, file))

        for json_file in json_files:
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)

                    # Extract tags
                    tags = data.get("tags", [])
                    for tag in tags:
                        tag_name = tag.strip() if isinstance(tag, str) else ""
                        if tag_name:
                            all_tags.add(tag_name)

            except Exception as e:
                print(f"Error reading {json_file}: {e}")

    return sorted(list(all_tags))


def load_all_models(selected_main_category=None, selected_sub_category=None):
    """Load all models from JSON files, optionally filtered by main and sub category"""
    all_models = []

    # If both main and sub category are selected
    if selected_main_category and selected_sub_category:
        # Find the main category folder
        main_folder = CATEGORY_FOLDERS.get(selected_main_category)
        if not main_folder or not os.path.exists(main_folder):
            return all_models

        # Find the sub-category folder
        sub_category_folder = None
        for folder_name in os.listdir(main_folder):
            if os.path.isdir(os.path.join(main_folder, folder_name)) and folder_name == selected_sub_category:
                sub_category_folder = os.path.join(main_folder, folder_name)
                break

        if not sub_category_folder:
            return all_models

        folders_to_scan = [sub_category_folder]

    # If only main category is selected
    elif selected_main_category:
        main_folder = CATEGORY_FOLDERS.get(selected_main_category)
        if not main_folder or not os.path.exists(main_folder):
            return all_models

        # Scan all sub-folders in the main category
        folders_to_scan = []
        for folder_name in os.listdir(main_folder):
            folder_path = os.path.join(main_folder, folder_name)
            if os.path.isdir(folder_path):
                folders_to_scan.append(folder_path)

    # If no category is selected
    else:
        folders_to_scan = []
        for folder in CATEGORY_FOLDERS.values():
            if os.path.exists(folder):
                folders_to_scan.append(folder)
                # Also include all subfolders
                for subfolder in os.listdir(folder):
                    subfolder_path = os.path.join(folder, subfolder)
                    if os.path.isdir(subfolder_path):
                        folders_to_scan.append(subfolder_path)

    for folder in folders_to_scan:
        # Get all JSON files in the folder (including nested ones)
        json_files = []
        for root, dirs, files in os.walk(folder):
            for file in files:
                if file.endswith('.json'):
                    json_files.append(os.path.join(root, file))

        for json_file in json_files:
            try:
                with open(json_file, 'r', encoding='utf-8') as f:
                    data = json.load(f)
                    # Use filename without extension as slug
                    slug = os.path.splitext(os.path.basename(json_file))[0]

                    # Determine main and sub category from file path
                    main_category = None
                    sub_category = None

                    # Extract from folder path
                    path_parts = json_file.split(os.sep)
                    for part in path_parts:
                        if part.startswith('json_'):
                            main_category = part.replace('json_', '')

                    # Extract sub-category (folder name within main category folder)
                    if len(path_parts) >= 2:
                        main_folder_idx = -1
                        for i, part in enumerate(path_parts):
                            if part.startswith('json_'):
                                main_folder_idx = i
                                break

                        if main_folder_idx != -1 and len(path_parts) > main_folder_idx + 1:
                            sub_category = path_parts[main_folder_idx + 1]

                    # Calculate current metrics
                    metrics = calculate_metrics(data, datetime.now(timezone.utc))

                    all_models.append({
                        "data": data,
                        "slug": slug,
                        "age_days": metrics["age_days"],
                        "main_category": main_category,
                        "sub_category": sub_category,
                        "folder": folder,
                        "file_path": json_file
                    })

            except Exception as e:
                print(f"Error loading {json_file}: {e}")

    return all_models


def get_sub_categories_for_main(main_category):
    """Get all sub-categories for a given main category"""
    if not main_category:
        return {}

    # Find the category ID for this main category
    category_id = None
    for cat_id, cat_name in CATEGORY_MAP.items():
        if cat_name == main_category:
            category_id = cat_id
            break

    if not category_id:
        return {}

    # Get sub-categories for this category ID
    sub_cats = SUB_CATEGORIES.get(category_id, {})

    # Convert to display names
    result = {}
    for sub_id, sub_name in sub_cats.items():
        # Check if sub-category folder exists
        main_folder = CATEGORY_FOLDERS.get(main_category)
        if main_folder and os.path.exists(main_folder):
            sub_folder = os.path.join(main_folder, sub_name)
            if os.path.exists(sub_folder):
                result[sub_name] = sub_name.replace('-', ' ').title()

    return result


# -----------------------------
# ANALYSIS PAGE WITH FILTERS
# -----------------------------
@app.route("/analysis")
def analysis():
    # Get filter parameters from request
    page = int(request.args.get("page", 1))
    limit = 20
    offset = (page - 1) * limit

    # Main category filter
    main_category_filter = request.args.get("main_category", "")

    # Sub-category filter
    sub_category_filter = request.args.get("sub_category", "")

    # If no main category is selected, show only category selection
    if not main_category_filter:
        main_categories = {cat_name: cat_name.replace('-', ' ').title() for cat_name in CATEGORY_MAP.values()}
        return render_template("analysis.html",
                               data=[],
                               page=page,
                               total_pages=1,
                               filters={},
                               main_categories=main_categories,
                               sub_categories={},
                               all_tags=[],
                               category_selected=False,
                               sub_category_selected=False,
                               show_results=False)

    # Get sub-categories for the selected main category
    sub_categories = get_sub_categories_for_main(main_category_filter)

    # If no sub-category is selected but main category is, show sub-category selection
    if not sub_category_filter and main_category_filter:
        main_categories = {cat_name: cat_name.replace('-', ' ').title() for cat_name in CATEGORY_MAP.values()}
        return render_template("analysis.html",
                               data=[],
                               page=page,
                               total_pages=1,
                               filters={"main_category": main_category_filter},
                               main_categories=main_categories,
                               sub_categories=sub_categories,
                               all_tags=[],
                               category_selected=True,
                               sub_category_selected=False,
                               show_results=False)

    # Get other filter values with defaults
    min_downloads = request.args.get("min_downloads", "0")
    min_likes = request.args.get("min_likes", "0")
    min_comments = request.args.get("min_comments", "0")
    min_collections = request.args.get("min_collections", "0")
    max_age_days = request.args.get("max_age_days", "")

    # Date range filters
    start_date = request.args.get("start_date", "")
    end_date = request.args.get("end_date", "")

    # Tag filter (removed category filter)
    tag_filter = request.args.get("tag", "")

    # Load models based on main and sub category selection
    all_models_data = load_all_models(main_category_filter, sub_category_filter)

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

        # Tag filter (only tag filter remains)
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
            "main_category": model_info.get("main_category", ""),
            "sub_category": model_info.get("sub_category", ""),
            "categories": cat_tags["categories"],
            "tags": cat_tags["tags"],
            "designer_name": designer["name"],
            "designer_handle": designer["handle"],
            "designer_level": designer["level"],
            "create_time": create_time,
            "release_date": create_time.split("T")[0] if create_time else ""
        })

    # Get unique tags for filter dropdowns
    all_tags = get_all_tags(main_category_filter, sub_category_filter)

    # Pass filter values back to template
    filter_values = {
        "min_downloads": min_downloads,
        "min_likes": min_likes,
        "min_comments": min_comments,
        "min_collections": min_collections,
        "max_age_days": max_age_days,
        "start_date": start_date,
        "end_date": end_date,
        "main_category": main_category_filter,
        "sub_category": sub_category_filter,
        "tag": tag_filter
    }

    # Main categories for the dropdown
    main_categories = {cat_name: cat_name.replace('-', ' ').title() for cat_name in CATEGORY_MAP.values()}

    return render_template("analysis.html",
                           data=data,
                           page=page,
                           total_pages=total_pages,
                           filters=filter_values,
                           main_categories=main_categories,
                           sub_categories=sub_categories,
                           all_tags=all_tags,
                           category_selected=True,
                           sub_category_selected=True,
                           show_results=True)


# -----------------------------
# DETAIL PAGE
# -----------------------------
@app.route("/model/<slug>")
def model_detail(slug):
    # Search for the model in all category folders
    json_file = None
    main_category = None
    sub_category = None

    for cat_name, folder in CATEGORY_FOLDERS.items():
        if not os.path.exists(folder):
            continue

        # Search in main folder and all subfolders
        for root, dirs, files in os.walk(folder):
            for file in files:
                if file == f"{slug}.json":
                    json_file = os.path.join(root, file)
                    main_category = cat_name
                    # Extract sub-category from path
                    path_parts = json_file.split(os.sep)
                    main_folder_idx = -1
                    for i, part in enumerate(path_parts):
                        if part.startswith('json_'):
                            main_folder_idx = i
                            break

                    if main_folder_idx != -1 and len(path_parts) > main_folder_idx + 1:
                        sub_category = path_parts[main_folder_idx + 1]
                    break
            if json_file:
                break
        if json_file:
            break

    if not json_file:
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
        create_time=create_time,
        main_category=main_category,
        sub_category=sub_category
    )


@app.route("/get-sub-categories")
def get_sub_categories():
    main_category = request.args.get("main_category", "")
    sub_categories = get_sub_categories_for_main(main_category)

    return jsonify({
        "sub_categories": sub_categories
    })


@app.route("/get-tags")
def get_tags():
    main_category = request.args.get("main_category", "")
    sub_category = request.args.get("sub_category", "")
    all_tags = get_all_tags(main_category, sub_category)

    return jsonify({
        "tags": all_tags
    })


# -----------------------------
# MAIN PAGE (Simple List)
# -----------------------------
@app.route("/")
def home():
    page = int(request.args.get("page", 1))
    limit = 20
    offset = (page - 1) * limit

    # Specific folder to read from
    specific_main_category = "3d-printer"
    specific_sub_category = "3d-printer-accessories"

    # Load models only from the specific folder
    all_models_data = []

    # Build the specific folder path
    main_folder = CATEGORY_FOLDERS.get(specific_main_category)
    if main_folder and os.path.exists(main_folder):
        specific_folder = os.path.join(main_folder, specific_sub_category)

        if os.path.exists(specific_folder):
            # Get all JSON files in the specific folder
            json_files = []
            for root, dirs, files in os.walk(specific_folder):
                for file in files:
                    if file.endswith('.json'):
                        json_files.append(os.path.join(root, file))

            for json_file in json_files:
                try:
                    with open(json_file, 'r', encoding='utf-8') as f:
                        data = json.load(f)
                        slug = os.path.splitext(os.path.basename(json_file))[0]

                        # Calculate current metrics
                        metrics = calculate_metrics(data, datetime.now(timezone.utc))

                        all_models_data.append({
                            "data": data,
                            "slug": slug,
                            "age_days": metrics["age_days"],
                            "main_category": specific_main_category,
                            "sub_category": specific_sub_category,
                            "folder": specific_folder,
                            "file_path": json_file
                        })

                except Exception as e:
                    print(f"Error loading {json_file}: {e}")
        else:
            print(f"Folder not found: {specific_folder}")
    else:
        print(f"Main folder not found: {main_folder}")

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
            "model_url": f"https://makerworld.com/en/models/{model_id}-{slug}" if slug else "#",
            "main_category": model_info.get("main_category", ""),
            "sub_category": model_info.get("sub_category", "")
        })

    # For the home page, we don't need the category dropdowns since we're only showing one category
    # But you can still pass them if you want to keep the template consistent
    main_categories = {cat_name: cat_name.replace('-', ' ').title() for cat_name in CATEGORY_MAP.values()}

    # Get sub-categories for 3d-printer
    sub_categories = get_sub_categories_for_main(specific_main_category)

    return render_template("home.html",
                           data=data,
                           page=page,
                           total_pages=total_pages,
                           main_categories=main_categories,
                           sub_categories=sub_categories,
                           selected_main_category=specific_main_category,
                           selected_sub_category=specific_sub_category)

# Global variables
log_queue = queue.Queue()
scraping_running = False  # FIXED: Changed from 'scraping_running' to 'scraping_running'
total_models = 0
models_processed = 0
selected_categories = []  # List of (parent_id, sub_id) tuples

# ----------------------------------------
# LOGGING
# ----------------------------------------
def log(msg):
    """Push logs to the queue + print on terminal"""
    timestamp = datetime.now().strftime("%H:%M:%S")
    entry = f"[{timestamp}] {msg}"
    print(entry)
    log_queue.put(entry)


# ----------------------------------------
# PLAYWRIGHT OPTIONS
# ----------------------------------------
def make_playwright_options():
    return {
        "headless": True,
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
        "ignore_default_args": ["--enable-automation"],
    }


# ----------------------------------------
# GET SSG HASH
# ----------------------------------------
def get_ssg_hash_playwright():
    try:
        with sync_playwright() as p:
            browser = p.chromium.launch(**make_playwright_options())
            page = browser.new_page(user_agent="Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                                               "AppleWebKit/537.36 (KHTML, like Gecko) "
                                               "Chrome/120.0.0.0 Safari/537.36")

            page.goto("https://makerworld.com/en/3d-models", timeout=15000)
            scripts = page.query_selector_all("script[src*='_ssgManifest.js']")
            for s in scripts:
                src = s.get_attribute("src")
                if src:
                    match = re.search(r'/static/([^/]+)/_ssgManifest\.js', src)
                    if match:
                        browser.close()
                        return match.group(1)

            browser.close()
            return None
    except Exception as e:
        log(f"❌ Error getting SSG hash: {e}")
        return None


# ----------------------------------------
# FETCH MODEL DETAIL
# ----------------------------------------
def fetch_model_detail(model, ssg_hash, folder_path):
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

            page.route("**/*", lambda route: route.abort()
            if route.request.resource_type == "image"
            else route.continue_())

            page.goto(url, timeout=10000)
            content = page.inner_text("body")

            if content:
                detail_json = json.loads(content)
                design = detail_json.get("pageProps", {}).get("design")

                if design:
                    os.makedirs(folder_path, exist_ok=True)
                    file_path = os.path.join(folder_path, f"{slug}.json")
                    with open(file_path, "w", encoding="utf-8") as f:
                        json.dump(design, f, indent=2, ensure_ascii=False)


            browser.close()
    except Exception as e:
        log(f"❌ Failed to fetch {slug}: {e}")


# ----------------------------------------
# GET TOTAL MODELS FOR SUB-CATEGORY
# ----------------------------------------
def get_total_models_subcategory(parent_id, sub_id):
    """Fetch total number of models for a specific sub-category"""
    url = f"https://makerworld.com/api/v1/search-service/select/design2?categories={parent_id}&subCategories={sub_id}&limit=0&offset=0"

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
                return total
            return 0

    except Exception as e:
        log(f"❌ Failed to get total models for sub-category {sub_id}: {e}")
        return 0


# ----------------------------------------
# SCRAPE BATCH FOR SUB-CATEGORY
# ----------------------------------------
def scrape_batch_subcategory(parent_id, sub_id, ssg_hash, offset, folder_path, max_threads=10):
    """Scrape a batch of 20 models for a sub-category"""
    api_url = f"https://makerworld.com/api/v1/search-service/select/design2?categories={parent_id}&subCategories={sub_id}&limit=20&offset={offset}"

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
                    executor.submit(fetch_model_detail, model, ssg_hash, folder_path)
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


# ----------------------------------------
# SCRAPER THREAD
# ----------------------------------------
def scraper_thread():
    global scraping_running, total_models, models_processed, selected_categories

    if not selected_categories:
        log("⚠ No categories selected!")
        scraping_running = False
        return

    scraping_running = True
    models_processed = 0
    total_models = 0

    # Calculate total models across all selected sub-categories
    log("📊 Calculating total models across selected categories...")
    for parent_id, sub_id in selected_categories:
        total = get_total_models_subcategory(parent_id, sub_id)
        total_models += total
        sub_name = SUB_CATEGORIES[parent_id][sub_id]
        log(f"  - {sub_name}: {total} models")

    log(f"🎯 Total models to scrape: {total_models}")

    # Scrape each selected sub-category
    for idx, (parent_id, sub_id) in enumerate(selected_categories):
        if not scraping_running:
            break

        parent_name = CATEGORY_MAP.get(parent_id, f"category-{parent_id}")
        sub_name = SUB_CATEGORIES[parent_id][sub_id]

        log("=" * 50)
        log(f"🏷️  CATEGORY: {parent_name} > {sub_name} (ID: {sub_id})")
        log("=" * 50)

        # Create folder structure
        # FIXED: Changed from "json_categories" to "json_" + parent_name
        folder_path = f"json_{parent_name}/{sub_name}"
        os.makedirs(folder_path, exist_ok=True)

        # Get SSG hash for this category
        time.sleep(2)
        log("🔍 Getting dynamic hash...")
        ssg_hash = get_ssg_hash_playwright()
        if not ssg_hash:
            log("❌ Could not find SSG hash. Skipping.")
            continue

        log(f"✅ Hash found: {ssg_hash}")

        # Get total for this sub-category
        sub_total = get_total_models_subcategory(parent_id, sub_id)
        log(f"📊 Sub-category total: {sub_total} models")

        if sub_total == 0:
            log("⚠ No models found. Skipping.")
            continue

        # Scrape in batches
        offset = 0
        batch_size = 20

        while scraping_running and offset < sub_total:
            log(f"📦 Fetching batch {offset // batch_size + 1} (offset: {offset})")

            ok = scrape_batch_subcategory(parent_id, sub_id, ssg_hash, offset, folder_path)

            if not ok:
                log(f"❌ Failed batch at offset {offset}. Breaking.")
                break

            offset += batch_size
            models_processed += min(batch_size, sub_total - offset)

            # Calculate progress
            overall_progress = (models_processed / total_models * 100) if total_models > 0 else 0
            sub_progress = (offset / sub_total * 100) if sub_total > 0 else 0

            log(f"✅ Batch OK. Sub-category: {sub_progress:.1f}% | Overall: {overall_progress:.1f}%")

            time.sleep(1)  # Rate limiting

        log(f"🏁 Finished {parent_name}/{sub_name}")
        log("-" * 50)

        # Break between categories
        if idx < len(selected_categories) - 1:
            log("⏸️  Pausing before next category...")
            time.sleep(3)

    log("🎉 ALL CATEGORIES COMPLETED!")
    scraping_running = False


# ----------------------------------------
# FLASK ROUTES
# ----------------------------------------
@app.route("/scrape-stream")
def scrape_stream():
    def generate():
        while True:
            msg = log_queue.get()
            yield f"data: {msg}\n\n"

    return Response(generate(), mimetype="text/event-stream")


@app.route("/scrape", methods=["GET", "POST"])
def scrape():
    global scraping_running, selected_categories

    if request.method == "POST":
        if not scraping_running:
            # Get selected categories from form
            selected_items = request.form.getlist('categories')
            selected_categories = []

            # Parse selected categories
            for item in selected_items:
                try:
                    parent_id, sub_id = map(int, item.split('_'))
                    selected_categories.append((parent_id, sub_id))
                except:
                    continue

            if not selected_categories:
                return jsonify({"status": "error", "message": "No categories selected"})

            log(f"🔧 Starting scraper with {len(selected_categories)} sub-categories...")
            t = threading.Thread(target=scraper_thread)
            t.start()
            return jsonify({"status": "success", "message": "Scraper started"})
        else:
            return jsonify({"status": "error", "message": "Scraper is already running"})

    # GET request - render template
    return render_template("scrape.html", running=scraping_running)


@app.route("/stop", methods=["POST"])
def stop_scraper():
    global scraping_running
    scraping_running = False
    log("🛑 Scraper stop requested by user")
    return jsonify({"status": "success", "message": "Scraper stop requested"})


@app.route("/scrape-stats")
def get_scrape_stats():
    global total_models, models_processed, scraping_running

    # Count existing JSON files
    json_files = []
    # Check for files in the new folder structure: json_<parent>/<sub>/
    for parent_id, parent_name in CATEGORY_MAP.items():
        if parent_id in SUB_CATEGORIES:
            for sub_id, sub_name in SUB_CATEGORIES[parent_id].items():
                folder_path = f"json_{parent_name}/{sub_name}"
                if os.path.exists(folder_path):
                    files = glob.glob(os.path.join(folder_path, "*.json"))
                    json_files.extend(files)

    existing_files = len(json_files)

    progress = 0
    if total_models > 0:
        progress = min(100, (models_processed / total_models) * 100)

    return {
        "running": scraping_running,
        "total_models": total_models,
        "models_processed": models_processed,
        "existing_files": existing_files,
        "progress": progress,
        "selected_count": len(selected_categories)
    }


@app.route("/get-categories")
def get_categories():
    """API endpoint to get category hierarchy"""
    categories = []
    for parent_id, parent_name in CATEGORY_MAP.items():
        subcats = []
        if parent_id in SUB_CATEGORIES:
            for sub_id, sub_name in SUB_CATEGORIES[parent_id].items():
                subcats.append({
                    "id": f"{parent_id}_{sub_id}",
                    "name": sub_name,
                    "display": f"{parent_name} → {sub_name}"
                })

        categories.append({
            "parent_id": parent_id,
            "parent_name": parent_name,
            "subcategories": subcats
        })

    return jsonify(categories)


import os
if __name__ == "__main__":
    port = int(os.environ.get("PORT", 5002))
    app.run(host="0.0.0.0", port=port)
