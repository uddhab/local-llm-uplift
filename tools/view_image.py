import base64
import mimetypes
from pathlib import Path
from typing import Any

TOOL_DEFINITION = {
    "name": "view_image",
    "description": "Read an image file from the filesystem so you can view it and analyze its contents. Use this tool when the user asks you to look at a picture.",
    "parameters": {
        "type": "object",
        "properties": {
            "path": {
                "type": "string",
                "description": "Absolute or relative path to the image file to view",
            },
        },
        "required": ["path"],
    },
}

MAX_IMAGE_SIZE = 10 * 1024 * 1024  # 10 MB

def handler(path: str) -> dict[str, Any] | str:
    p = Path(path)
    if not p.exists():
        return f"Error: image file not found: {path}"
    if not p.is_file():
        return f"Error: not a file: {path}"
    if p.stat().st_size > MAX_IMAGE_SIZE:
        return f"Error: image file too large (>{MAX_IMAGE_SIZE // (1024*1024)}MB): {path}"
    
    mime_type, _ = mimetypes.guess_type(str(p))
    if not mime_type or not mime_type.startswith("image/"):
        # Fallback for "any image" if mimetypes fails to identify an obscure format
        mime_type = "image/jpeg"

    try:
        data = p.read_bytes()
        b64_data = base64.b64encode(data).decode('utf-8')
    except Exception as e:
        return f"Error reading image: {e}"

    return {
        "__image_response__": True,
        "path": str(p),
        "image_url": f"data:{mime_type};base64,{b64_data}"
    }
