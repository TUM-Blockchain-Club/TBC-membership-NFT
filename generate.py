import os
import json
import logging
import requests
from io import BytesIO
from typing import Dict, Any, Optional, Tuple
from pathlib import Path

from PIL import Image, ImageDraw, ImageFont
from supabase import create_client, Client
from dotenv import load_dotenv

# Initialize environment and logging
load_dotenv()
logging.basicConfig(
    level=logging.INFO, 
    format='%(asctime)s - %(levelname)s - %(message)s',
    datefmt='%H:%M:%S'
)
logger = logging.getLogger(__name__)

# --- CONFIGURATION ---

# Database & Storage
SUPABASE_URL = os.getenv("SUPABASE_URL")
SUPABASE_KEY = os.getenv("SUPABASE_KEY")
STORAGE_BUCKET_NAME = os.getenv("STORAGE_BUCKET")

# File System Paths
ASSETS_DIR = Path("assets")
OUTPUT_IMG_DIR = Path("output/images")
OUTPUT_JSON_DIR = Path("output/json")
FONT_PATH = "fonts/Inter-Bold.ttf"

# Visual Settings
FONT_SIZE_HEADER = 40
FONT_SIZE_BODY = 24

# Layout Coordinates (X, Y)
POS_AVATAR = (100, 300)      
SIZE_AVATAR = (400, 500)     
POS_TEXT_BATCH = (120, 850)  
POS_TEXT_NAME = (120, 900)   
POS_TEXT_UNI = (120, 950)    
POS_TEXT_PROJ = (120, 1000)  

# Mapping Departments to Overlay Files
DEPT_MAP = {
    "Marketing": "overlay_marketing.png",
    "IT": "overlay_it&dev.png",
    "IT & Dev": "overlay_it&dev.png",
    "Legal": "overlay_legal&finance.png",
    "Education": "overlay_education.png",
    "Industry": "overlay_industry.png",
    "Board": "overlay_board.png",
    "Web3 Talents": "overlay_web3_talents.png",
    "External Relations": "overlay_external_relations.png"
}

# --- HELPER FUNCTIONS ---

def fetch_avatar(member: Dict[str, Any]) -> Image.Image:
    """
    Downloads the user's avatar from Supabase Storage. 
    Returns a black placeholder if the image is missing or the request fails.
    """
    image_path = member.get('Picture')
    member_name = member.get('Name') or "Unknown"

    # Fallback if no path exists in DB
    if not image_path or image_path == "NULL":
        logger.warning(f"No picture path found for {member_name}. Using placeholder.")
        return Image.new('RGBA', SIZE_AVATAR, (20, 20, 20, 255))

    # Clean the path string to ensure valid URL structure
    clean_path = image_path.strip().lstrip('/')
    full_url = f"{SUPABASE_URL}/storage/v1/object/public/{STORAGE_BUCKET_NAME}/{clean_path}"

    try:
        response = requests.get(full_url, timeout=10)
        response.raise_for_status()
        return Image.open(BytesIO(response.content)).convert("RGBA")
    except Exception as e:
        logger.error(f"Failed to download image for {member_name} ({clean_path}): {e}")
        return Image.new('RGBA', SIZE_AVATAR, (20, 20, 20, 255))


def crop_center_and_resize(img: Image.Image, target_size: Tuple[int, int]) -> Image.Image:
    """
    Calculates the aspect ratio to crop the image from the center,
    ensuring it fills the target size without distortion.
    """
    img_ratio = img.width / img.height
    target_ratio = target_size[0] / target_size[1]

    if img_ratio > target_ratio:
        # Image is wider than target
        new_width = int(target_ratio * img.height)
        offset = (img.width - new_width) // 2
        img = img.crop((offset, 0, offset + new_width, img.height))
    else:
        # Image is taller than target
        new_height = int(img.width / target_ratio)
        offset = (img.height - new_height) // 2
        img = img.crop((0, offset, img.width, offset + new_height))

    return img.resize(target_size, Image.Resampling.LANCZOS)


def load_fonts() -> Tuple[ImageFont.FreeTypeFont, ImageFont.FreeTypeFont]:
    """Attempts to load custom fonts, falls back to default if missing."""
    try:
        header = ImageFont.truetype(FONT_PATH, FONT_SIZE_HEADER)
        body = ImageFont.truetype(FONT_PATH, FONT_SIZE_BODY)
        return header, body
    except OSError:
        logger.warning(f"Font file not found at {FONT_PATH}. Using system default.")
        return ImageFont.load_default(), ImageFont.load_default()


# --- CORE LOGIC ---

def create_nft(member: Dict[str, Any]):
    """
    Composites the final NFT image: Base -> Avatar -> Overlay -> Text.
    Saves the resulting Image and JSON Metadata.
    """
    safe_name = member.get('Name') or "Unknown Member"
    logger.info(f"Processing NFT for: {safe_name}")

    # 1. Load Base Layer
    try:
        base_path = ASSETS_DIR / "base.png"
        base = Image.open(base_path).convert("RGBA")
    except FileNotFoundError:
        logger.critical("Base asset missing: assets/base.png")
        return

    # 2. Process & Paste Avatar
    raw_avatar = fetch_avatar(member)
    processed_avatar = crop_center_and_resize(raw_avatar, SIZE_AVATAR)
    base.paste(processed_avatar, POS_AVATAR, processed_avatar)

    # 3. Apply Department Overlay
    dept_key = member.get('Department') or 'Board'
    overlay_filename = DEPT_MAP.get(dept_key)

    if overlay_filename:
        overlay_path = ASSETS_DIR / overlay_filename
        if overlay_path.exists():
            overlay = Image.open(overlay_path).convert("RGBA")
            base.paste(overlay, (0, 0), overlay)
        else:
            logger.warning(f"Overlay file missing: {overlay_filename}")
    else:
        logger.warning(f"No overlay mapping found for department: {dept_key}")

    # 4. Draw Text Information
    draw = ImageDraw.Draw(base)
    font_header, font_body = load_fonts()

    # Data Extraction with safe fallbacks
    text_batch = str(member.get('Semester Joined') or "")
    text_name = safe_name.upper()
    text_uni = str(member.get('Uni') or "")
    text_proj = str(member.get('Programs') or "")

    # Drawing
    draw.text(POS_TEXT_BATCH, text_batch, font=font_header, fill="white")
    draw.text(POS_TEXT_NAME, text_name, font=font_header, fill="white")
    draw.text(POS_TEXT_UNI, text_uni, font=font_body, fill="white")
    draw.text(POS_TEXT_PROJ, text_proj, font=font_body, fill="white")

    # 5. Save Image
    safe_id = member.get('ID') or safe_name.replace(" ", "_")
    filename = f"member_{safe_id}"
    
    img_save_path = OUTPUT_IMG_DIR / f"{filename}.png"
    base.save(img_save_path)

    # 6. Generate & Save Metadata
    metadata = {
        "name": f"TUM Blockchain - {safe_name}",
        "description": f"Member of {text_batch}",
        "image": f"ipfs://PLACEHOLDER/{filename}.png",
        "attributes": [
            {"trait_type": "Department", "value": dept_key},
            {"trait_type": "Batch", "value": text_batch},
        ]
    }

    json_save_path = OUTPUT_JSON_DIR / f"{filename}.json"
    with open(json_save_path, "w") as f:
        json.dump(metadata, f, indent=4)


# --- MAIN EXECUTION ---

if __name__ == "__main__":
    if not SUPABASE_KEY:
        logger.critical("Secrets missing. Please check your .env file.")
        exit(1)

    # Ensure output directories exist
    OUTPUT_IMG_DIR.mkdir(parents=True, exist_ok=True)
    OUTPUT_JSON_DIR.mkdir(parents=True, exist_ok=True)

    # Initialize Client
    supabase: Client = create_client(SUPABASE_URL, SUPABASE_KEY)

    try:
        logger.info("Fetching members from Supabase...")
        response = supabase.table("Members").select("*").eq("nft_consent", True).execute()
        members = response.data
        
        logger.info(f"Found {len(members)} members with NFT consent.")
        
        for member in members:
            create_nft(member)
            
        logger.info("Batch generation complete.")

    except Exception as e:
        logger.error(f"Database or Runtime Error: {e}")