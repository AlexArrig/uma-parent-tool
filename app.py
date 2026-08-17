import json
import os
import uuid
import requests
from flask import Flask, render_template, request, session, redirect, url_for
from itertools import combinations

app = Flask(__name__)
app.secret_key = "some_random_secret_key_for_session"

DATA_DIR = "data"

def load_json_file(filename):
    path = os.path.join(DATA_DIR, filename)
    if os.path.exists(path):
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    return {}

def veteran_matches_blue(v, target_stat, scope):
    if not target_stat:
        return True
    
    target_lower = target_stat.lower()
    has_in_main = any(
        f["category"] == "blue" and target_lower in f["name"].lower()
        for f in v.get("localized_factors", [])
    )
    
    if scope == "main":
        return has_in_main
    
    if has_in_main:
        return True
        
    for p in v.get("localized_parents", []):
        if any(
            pf.get("category") == "blue" and target_lower in pf.get("name", "").lower()
            for pf in p.get("factors", [])
        ):
            return True
            
    return False

@app.route("/", methods=["GET", "POST"])
def index():
    if "user_id" not in session:
        session["user_id"] = str(uuid.uuid4())
    user_id = session["user_id"]
    user_data_filename = f"data_{user_id}.json"

    char_map = load_json_file("characters.json")
    skill_map = load_json_file("skills.json")
    factor_map = load_json_file("factors.json")
    
    if request.method == "POST" and "data_file" in request.files:
        file = request.files["data_file"]
        if file and file.filename.endswith(".json"):
            try:
                os.makedirs(DATA_DIR, exist_ok=True)
                file.save(os.path.join(DATA_DIR, user_data_filename))
            except Exception as e:
                print("Error saving uploaded file:", e)

    raw_data = load_json_file(user_data_filename)
    veterans_list = raw_data if isinstance(raw_data, list) else raw_data.get("trained_chara_array", [])

    vet_lookup = {}
    for v in veterans_list:
        t_id = v.get("trained_chara_id")
        if t_id:
            vet_lookup[str(t_id)] = v

    localized_veterans = []
    
    for v in veterans_list:
        card_id = str(v.get("card_id"))
        char_info = char_map.get(card_id, {"name": f"Character #{card_id}", "title": "Custom Chara"})
        
        localized_skills = []
        for s in v.get("skill_array", []):
            s_id = str(s.get("skill_id"))
            s_info = skill_map.get(s_id, {"name": f"Skill ID {s_id}", "description": ""})
            localized_skills.append({
                "id": s_id,
                "name": s_info["name"],
                "level": s.get("level", 1),
                "description": s_info.get("description", "")
            })
            
        localized_factors = []
        for f in v.get("factor_info_array", []):
            f_id = str(f.get("factor_id"))
            f_info = factor_map.get(f_id, {"name": f"Factor #{f_id}", "type": 3, "star": 1, "description": ""})
            f_type = f_info.get("type", 3)
            star_count = f_info.get("star", 1)
            
            if f_type == 1:
                cat = "blue"
            elif f_type == 2:
                cat = "pink"
            else:
                cat = "white"
                
            localized_factors.append({
                "name": f_info["name"],
                "star": star_count,
                "category": cat,
                "description": f_info.get("description", "")
            })

        parents = []
        succession_array = v.get("succession_chara_array", [])
        succ_by_pos = {item.get("position_id"): item for item in succession_array}
        
        parent_configs = [
            {"id_key": "succession_trained_chara_id_1", "pos_id": 10},
            {"id_key": "succession_trained_chara_id_2", "pos_id": 20}
        ]
        
        for config in parent_configs:
            p_id = v.get(config["id_key"])
            p_data = None
            is_rental = False
            
            if p_id and str(p_id) in vet_lookup:
                p_data = vet_lookup[str(p_id)]
            else:
                p_data = succ_by_pos.get(config["pos_id"])
                is_rental = True
                
            if p_data:
                p_card_id = str(p_data.get("card_id"))
                p_char_info = char_map.get(p_card_id, {"name": f"Character #{p_card_id}", "title": "Rental / External"})
                
                p_factors = []
                for pf in p_data.get("factor_info_array", []):
                    pf_id = str(pf.get("factor_id"))
                    pf_info = factor_map.get(pf_id, {"name": f"Factor #{pf_id}", "type": 3, "star": 1})
                    pf_type = pf_info.get("type", 3)
                    p_factors.append({
                        "name": pf_info["name"],
                        "star": pf_info.get("star", 1),
                        "category": "blue" if pf_type == 1 else ("pink" if pf_type == 2 else "white")
                    })

                parents.append({
                    "name": p_char_info["name"],
                    "card_id": p_card_id,
                    "title": p_char_info["title"],
                    "is_rental": is_rental,
                    "owner_viewer_id": p_data.get("owner_viewer_id", 0),
                    "rank_score": p_data.get("rank_score", "N/A" if is_rental else "-"),
                    "speed": p_data.get("speed", "-"),
                    "stamina": p_data.get("stamina", "-"),
                    "power": p_data.get("power", "-"),
                    "guts": p_data.get("guts", "-"),
                    "wiz": p_data.get("wiz", "-"),
                    "factors": p_factors
                })
            else:
                parents.append({
                    "name": "Unknown Parent",
                    "card_id": "000000",
                    "title": "Inherited",
                    "is_rental": True,
                    "owner_viewer_id": 0,
                    "rank_score": "N/A",
                    "speed": "-", "stamina": "-", "power": "-", "guts": "-", "wiz": "-",
                    "factors": []
                })

        v["display_name"] = char_info["name"]
        v["display_title"] = char_info["title"]
        v["card_id"] = card_id
        v["localized_skills"] = localized_skills
        v["localized_factors"] = localized_factors
        v["localized_parents"] = parents
        
        # Calculate Main White Skills and Total White Skills (including grandparents in succession_chara_array)
        v_main_white_set = set()
        for f in localized_factors:
            if f["category"] == "white":
                v_main_white_set.add(f["name"])

        v_total_white_set = set(v_main_white_set)
        for p in parents:
            for pf in p.get("factors", []):
                if pf.get("category") == "white":
                    v_total_white_set.add(pf["name"])
                    
        for succ_item in succession_array:
            for sf in succ_item.get("factor_info_array", []):
                sf_id = str(sf.get("factor_id"))
                sf_info = factor_map.get(sf_id, {})
                if sf_info.get("type", 3) == 3:
                    v_total_white_set.add(sf_info.get("name", f"Factor #{sf_id}"))

        v["white_skill_set"] = v_total_white_set
        v["main_white_count"] = len(v_main_white_set)
        v["total_white_count"] = len(v_total_white_set)
        
        localized_veterans.append(v)

    sort_order = request.args.get("sort", "rank_desc")
    try:
        if sort_order == "rank_asc":
            localized_veterans.sort(key=lambda x: float(x.get("rank_score", 0)), reverse=False)
        elif sort_order == "main_white":
            localized_veterans.sort(key=lambda x: x.get("main_white_count", 0), reverse=True)
        elif sort_order == "total_white":
            localized_veterans.sort(key=lambda x: x.get("total_white_count", 0), reverse=True)
        else:
            localized_veterans.sort(key=lambda x: float(x.get("rank_score", 0)), reverse=True)
    except Exception:
        pass

    blue_factor = request.args.get("blue_factor", "")
    blue_scope = request.args.get("blue_scope", "all")
    pair_sort = request.args.get("pair_sort", "total")
    search_mode = request.args.get("search_mode", "local")
    
    filtered_veterans = [
        v for v in localized_veterans 
        if veteran_matches_blue(v, blue_factor, blue_scope)
    ]

    top_parent_pairs = []
    external_results = []
    external_title = ""
    action = request.args.get("action")
    
    if action == "local_sparks":
        parent_combinations = []
        for v1, v2 in combinations(filtered_veterans, 2):
            if v1.get("card_id") == v2.get("card_id"):
                continue
                
            combined_white = {}
            for f in v1.get("localized_factors", []) + v2.get("localized_factors", []):
                if f["category"] == "white":
                    name = f["name"]
                    if name not in combined_white or f["star"] > combined_white[name]["star"]:
                        combined_white[name] = f
            for p in v1.get("localized_parents", []) + v2.get("localized_parents", []):
                for pf in p.get("factors", []):
                    if pf.get("category") == "white":
                        name = pf["name"]
                        if name not in combined_white or pf["star"] > combined_white[name]["star"]:
                            combined_white[name] = pf
                            
            unique_white_list = list(combined_white.values())

            main_white = {}
            for f in v1.get("localized_factors", []) + v2.get("localized_factors", []):
                if f["category"] == "white":
                    name = f["name"]
                    if name not in main_white or f["star"] > main_white[name]["star"]:
                        main_white[name] = f
            main_white_list = list(main_white.values())

            parent_combinations.append({
                "parent1": v1,
                "parent2": v2,
                "unique_white_count": len(unique_white_list),
                "main_white_count": len(main_white_list),
                "unique_white_factors": unique_white_list
            })

        if pair_sort == "main":
            parent_combinations.sort(key=lambda x: x["main_white_count"], reverse=True)
        else:
            parent_combinations.sort(key=lambda x: x["unique_white_count"], reverse=True)
            
        top_parent_pairs = parent_combinations[:20]

    # --- NEW: Added rental_min_custom support and dynamically fetch min_whites ---
    elif action in ["rental_min_20", "rental_min_custom", "rental_top_whites"]:
        # Fetch the dynamically requested number (defaulting to 20 if missing)
        min_whites_target = request.args.get("min_whites", 20, type=int)

        if action in ["rental_min_20", "rental_min_custom"]:
            external_title = f"Rental Parents (Min {min_whites_target} Whites) Ranked by Combined Unique White Skills"
            # Injected the variable into the URL
            url = f"https://uma.moe/api/v3/search?page=0&limit=100&search_type=inheritance&max_follower_num=999&parent_rank=1&min_main_white_count={min_whites_target}"
        else:
            external_title = "Top White Sparks Rental Parents Ranked vs Filtered Roster"
            url = "https://uma.moe/api/v3/search?page=0&limit=100&search_type=inheritance&max_follower_num=999&sort_by=white_count&sort_order=desc"
            
        api_key_header = request.args.get("api_key", "")
        headers = {"accept": "application/json"}
        if api_key_header:
            headers["X-API-Key"] = api_key_header

        try:
            res = requests.get(url, headers=headers, timeout=10)
            if res.status_code == 200:
                data = res.json()
                raw_items = []
                if isinstance(data, list):
                    raw_items = data
                elif isinstance(data, dict):
                    raw_items = data.get("items", data.get("results", data.get("data", [])))
                    if not raw_items:
                        for val in data.values():
                            if isinstance(val, list):
                                raw_items = val
                                break

                for item in raw_items:
                    inheritance = item.get("inheritance", {})
                    main_id = str(inheritance.get("main_parent_id", ""))
                    char_info = char_map.get(main_id, {"name": f"Character #{main_id}" if main_id else "External Character", "title": "Rental Parent"})
                    
                    rental_white_set = set()
                    rental_factors = []
                    factor_keys = ["factor_info_array", "factor_array", "factors", "blue_factors", "pink_factors", "white_factors", "white_sparks", "white_factor_array"]
                    for k in factor_keys:
                        arr = inheritance.get(k, item.get(k, []))
                        if isinstance(arr, list):
                            for f in arr:
                                if isinstance(f, dict):
                                    fid = str(f.get("factor_id", f.get("id", "")))
                                    star = f.get("star", 1)
                                else:
                                    fid = str(f)
                                    star = 1
                                f_info = factor_map.get(fid, {})
                                if f_info:
                                    f_type = f_info.get("type", 3)
                                    cat = "blue" if f_type == 1 else ("pink" if f_type == 2 else "white")
                                    if cat == "white":
                                        rental_white_set.add(f_info.get("name", f"Factor #{fid}"))
                                    else:
                                        if not any(rf["name"] == f_info.get("name") for rf in rental_factors):
                                            rental_factors.append({
                                                "name": f_info.get("name", f"Factor #{fid}"),
                                                "star": f_info.get("star", star),
                                                "category": cat
                                            })
                    
                    fallback_count = inheritance.get("white_count") or item.get("white_count") or 20
                    if not rental_white_set:
                        for i in range(int(fallback_count)):
                            rental_white_set.add(f"Rental_White_{main_id}_{i}")

                    best_combined_count = 0
                    best_vet_match = None
                    
                    if filtered_veterans:
                        for v in filtered_veterans:
                            v_set = v.get("white_skill_set", set())
                            if not v_set:
                                v_set = {f"Local_White_{v.get('card_id')}_{i}" for i in range(20)}
                                
                            combined_set = v_set.union(rental_white_set)
                            combined_count = len(combined_set)
                            if combined_count > best_combined_count:
                                best_combined_count = combined_count
                                best_vet_match = v
                    else:
                        best_combined_count = len(rental_white_set)

                    external_results.append({
                        "trainer_name": item.get("trainer_name", "Unknown Trainer"),
                        "account_id": item.get("account_id", "N/A"),
                        "follower_num": item.get("follower_num", "N/A"),
                        "chara_name": char_info.get("name", "External Character"),
                        "chara_title": char_info.get("title", "Rental"),
                        "white_count": inheritance.get("white_count", item.get("white_count", "N/A")),
                        "combined_unique_count": best_combined_count,
                        "best_veteran": best_vet_match,
                        "rank": inheritance.get("parent_rank", item.get("parent_rank", "N/A")),
                        "rental_factors": rental_factors
                    })
                
                external_results.sort(key=lambda x: x["combined_unique_count"], reverse=True)
                external_results = external_results[:20]
        except Exception as e:
            print("API Error Exception:", e)

    has_data_file = os.path.exists(os.path.join(DATA_DIR, user_data_filename))

    return render_template(
        "index.html", 
        veterans=localized_veterans, 
        current_sort=sort_order, 
        top_parent_pairs=top_parent_pairs,
        external_results=external_results,
        external_title=external_title,
        action_triggered=action,
        blue_factor=blue_factor,
        blue_scope=blue_scope,
        pair_sort=pair_sort,
        search_mode=search_mode,
        filtered_count=len(filtered_veterans),
        has_data_file=has_data_file
    )

if __name__ == "__main__":
    app.run(debug=True, port=5000)