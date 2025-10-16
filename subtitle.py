#!/usr/bin/env python3

import os
import sys
import subprocess
import json
import re
from typing import List, Tuple, Optional, Dict, Any
from PIL import Image

# Configuration
video_input = "Reel_15.mp4"
input_subtitle_file = "sub.srt"
subtitle_file = "translated.ass"
font_dir = "./fonts"
font_name = "Quiet Sans SemiBold"
font_size = 60
margin = 420
video_output = f'sub_{video_input}'
text_alignment = 2  # Bottom center
bold = True

# Rounded background settings
enable_rounded_background = True
background_padding_px = 7.6  # padding around text box in pixels
background_radius_px = 0   # corner radius
background_transparent = 120 # 0 solid .. 255 transparent (ASS alpha)
background_color_rgb = (0, 0, 0)  # black

# Shadow settings (ASS-compatible)
enable_shadow = False
shadow_color_rgb = (0, 0, 0)  # Red shadow
shadow_distance = 5           # Basic shadow depth (\shad)
shadow_angle = 135             # Shadow angle in degrees (0-360)
shadow_alpha = 0            # 50% transparency (0-255) (\4a)

shadow_angle = 360 - (shadow_angle - 90)
background_radius_px *= 2
# font_size = round(font_size * 1.33333)
# print(f"Font size: {font_size}")

from fontTools.ttLib import TTFont

def get_font_conversion_factor(font_path):
    font = TTFont(font_path)
    
    # Get metrics from OpenType tables
    units_per_em = font['head'].unitsPerEm
    win_ascent = font['OS/2'].usWinAscent
    win_descent = font['OS/2'].usWinDescent
    
    # Calculate conversion factor
    conversion_factor = (win_ascent + win_descent) / units_per_em
    
    return conversion_factor

def premiere_to_ass_fontsize(premiere_size, font_path):
    factor = get_font_conversion_factor(font_path)
    return int(premiere_size * factor)

font_size = premiere_to_ass_fontsize(font_size, f"{font_dir}/Flatit  QuietSansSemiBold.otf")
print(f"Font size: {font_size}")


# Calculate shadow offsets from angle
import math

def calculate_shadow_offsets(angle_degrees: float, distance: float) -> tuple:
    """Calculate shadow X and Y offsets from angle and distance"""
    angle_radians = math.radians(angle_degrees)
    x_offset = int(distance * math.cos(angle_radians))
    y_offset = int(distance * math.sin(angle_radians))
    return x_offset, y_offset

# Calculate initial shadow offsets
shadow_x_offset, shadow_y_offset = calculate_shadow_offsets(shadow_angle, shadow_distance)

def parse_srt_file(filename: str) -> List[Dict[str, Any]]:
    """Parse SRT file manually without external dependencies"""
    subtitles = []
    
    try:
        with open(filename, 'r', encoding='utf-8-sig') as f:  # utf-8-sig handles BOM
            content = f.read()
    except Exception as e:
        print(f"Error reading SRT file: {e}")
        return []
    
    # Split by double newlines to get subtitle blocks
    blocks = content.strip().split('\n\n')
    
    for block in blocks:
        lines = block.strip().split('\n')
        if len(lines) < 3:
            continue
        
        try:
            # Parse subtitle number - handle BOM if present
            subtitle_num_str = lines[0].strip()
            if subtitle_num_str.startswith('\ufeff'):
                subtitle_num_str = subtitle_num_str[1:]
            subtitle_num = int(subtitle_num_str)
            
            # Parse time codes
            time_line = lines[1]
            start_time, end_time = time_line.split(' --> ')
            
            # Convert SRT time directly to ASS time format
            start_ass = srt_to_ass_time(start_time)
            end_ass = srt_to_ass_time(end_time)
            
            # Get text (remaining lines)
            text = '\n'.join(lines[2:])
            
            subtitles.append({
                'number': subtitle_num,
                'start': start_ass,
                'end': end_ass,
                'text': text
            })
            
        except Exception as e:
            print(f"Error parsing subtitle block: {e}")
            continue
    
    return subtitles

def srt_to_ass_time(srt_time: str) -> str:
    """Convert SRT time format directly to ASS time format"""
    # SRT format: HH:MM:SS,mmm
    # ASS format: H:MM:SS.CC (centiseconds)
    time_str = srt_time.replace(',', '.')
    parts = time_str.split(':')
    
    hours = int(parts[0])
    minutes = int(parts[1])
    seconds_parts = parts[2].split('.')
    seconds = int(seconds_parts[0])
    milliseconds = int(seconds_parts[1]) if len(seconds_parts) > 1 else 0
    
    # Convert milliseconds to centiseconds
    centiseconds = milliseconds // 10
    
    return f"{hours:01d}:{minutes:02d}:{seconds:02d}.{centiseconds:02d}"

def measure_text_bounds_ffmpeg(text: str, font_name: str, font_size: int, video_width: int, video_height: int, alignment: int, margin: int) -> Tuple[int, int, int, int]:
    """
    Measure text bounds using FFmpeg rendering (exactly like Subtitle Edit)
    This replicates the exact process from CalcAllPositionsAndSizes()
    """
    try:
        import tempfile
        import subprocess
        from PIL import Image
        
        # Clean text from ASS tags (like Subtitle Edit does)
        clean_text = re.sub(r'\{[^}]*\}', '', text)
        clean_text = re.sub(r'\\fad\([\d\.,]*\)', '', clean_text)
        clean_text = re.sub(r'\\fade\([\d\.,]*\)', '', clean_text)
        
        # Convert newlines to ASS format (\N)
        clean_text = clean_text.replace('\n', '\\N')
        
        if not clean_text.strip():
            return 0, 0, 0, 0
        
        # Create temporary files
        with tempfile.TemporaryDirectory() as temp_dir:
            # Create a temporary ASS file with just this subtitle (exactly like Subtitle Edit)
            ass_file = os.path.join(temp_dir, "temp.ass")
            video_file = os.path.join(temp_dir, "temp.mkv")
            output_file = os.path.join(temp_dir, "output.mp4")
            frame_file = os.path.join(temp_dir, "frame.png")
            
            # Create ASS content (matching Subtitle Edit's format exactly)
            ass_content = f"""[Script Info]
Title: Text Measurement
ScriptType: v4.00+
PlayResX: {video_width}
PlayResY: {video_height}
ScaledBorderAndShadow: Yes

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: Default,{font_name},{font_size},&H00FFFFFF,&H0000FFFF,&H00000000,&H00000000,0,0,0,0,100,100,0,0,1,0,3.0,{alignment},0,0,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
Dialogue: 0,0:00:00.00,0:00:01.00,Default,,0,0,0,,{clean_text}
"""
            
            with open(ass_file, 'w', encoding='utf-8') as f:
                f.write(ass_content)
            
            # Create a blank video (exactly like Subtitle Edit's VideoPreviewGenerator.GenerateVideoFile)
            create_blank_cmd = [
                'ffmpeg', '-y', '-f', 'lavfi', '-i', f'color=black:size={video_width}x{video_height}:duration=1',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', video_file
            ]
            
            result = subprocess.run(create_blank_cmd, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"Error creating blank video: {result.stderr}")
                return estimate_text_bounds_simple(text, font_size, video_width, video_height, alignment)
            
            # Render subtitle onto video (exactly like Subtitle Edit's GetFfmpegProcess)
            render_cmd = [
                'ffmpeg', '-y', '-i', video_file, 
                '-vf', f'scale={video_width}:{video_height},ass={os.path.basename(ass_file)}',
                '-g', '30', '-bf', '2', '-s', f'{video_width}x{video_height}',
                '-c:v', 'libx264', '-pix_fmt', 'yuv420p', output_file
            ]
            
            result = subprocess.run(render_cmd, capture_output=True, text=True, cwd=temp_dir)
            if result.returncode != 0:
                print(f"Error rendering subtitle: {result.stderr}")
                return estimate_text_bounds_simple(text, font_size, video_width, video_height, alignment)
            
            # Extract frame (like VideoPreviewGenerator.GetScreenShotsForEachFrame)
            extract_cmd = [
                'ffmpeg', '-y', '-i', output_file, '-frames:v', '1', '-f', 'image2', frame_file
            ]
            
            result = subprocess.run(extract_cmd, capture_output=True, text=True)
            if result.returncode != 0:
                print(f"Error extracting frame: {result.stderr}")
                return estimate_text_bounds_simple(text, font_size, video_width, video_height, alignment)
            
            # Analyze the rendered image (exactly like NikseBitmap)
            if os.path.exists(frame_file):
                with Image.open(frame_file) as img:
                    # Convert to RGBA if needed
                    if img.mode != 'RGBA':
                        img = img.convert('RGBA')
                    
                    # Find text bounds by analyzing pixels (exactly like NikseBitmap)
                    left, top, right, bottom = find_text_bounds_in_image_exact(img)
                    
                    if right > left and bottom > top:
                        return left, top, right, bottom
                    else:
                        return estimate_text_bounds_simple(text, font_size, video_width, video_height, alignment)
            else:
                return estimate_text_bounds_simple(text, font_size, video_width, video_height, alignment)
                
    except Exception as e:
        print(f"Error in FFmpeg measurement: {e}")
        return estimate_text_bounds_simple(text, font_size, video_width, video_height, alignment)

def find_text_bounds_in_image_exact(img: Image.Image) -> Tuple[int, int, int, int]:
    """
    Find text bounds in rendered image by analyzing pixels (exactly like NikseBitmap)
    Replicates CalcTopCropping, CalcBottomCropping, CalcLeftCropping, CalcRightCropping
    """
    width, height = img.size
    pixels = img.load()
    
    # Background color (black) - exactly like Subtitle Edit
    background_color = (0, 0, 0, 255)
    
    # Find top bound (exactly like CalcTopCropping)
    top = 0
    for y in range(height):
        if not is_horizontal_line_color(pixels, width, y, background_color, 9):
            top = y
            break
    
    # Find bottom bound (exactly like CalcBottomCropping)
    bottom = height - 1
    for y in range(height - 1, -1, -1):
        if not is_horizontal_line_color(pixels, width, y, background_color, 9):
            bottom = y
            break
    
    # Find left bound (exactly like CalcLeftCropping)
    left = 0
    for x in range(width):
        if not is_vertical_line_color(pixels, height, x, background_color, 9):
            left = x
            break
    
    # Find right bound (exactly like CalcRightCropping)
    right = width - 1
    for x in range(width - 1, -1, -1):
        if not is_vertical_line_color(pixels, height, x, background_color, 9):
            right = x
            break
    
    return left, top, right + 1, bottom + 1

def is_horizontal_line_color(pixels, width: int, y: int, color: tuple, tolerance: int) -> bool:
    """
    Check if horizontal line is the specified color (exactly like NikseBitmap.IsHorizontalLineColor)
    """
    for x in range(width):
        pixel_color = pixels[x, y]
        if not is_color_close(pixel_color, color, tolerance):
            return False
    return True

def is_vertical_line_color(pixels, height: int, x: int, color: tuple, tolerance: int) -> bool:
    """
    Check if vertical line is the specified color (exactly like NikseBitmap.IsVerticalLineColor)
    """
    for y in range(height):
        pixel_color = pixels[x, y]
        if not is_color_close(pixel_color, color, tolerance):
            return False
    return True

def is_color_close(color1: tuple, color2: tuple, max_diff: int) -> bool:
    """
    Check if two colors are close (exactly like NikseBitmap.IsColorClose)
    """
    if len(color1) >= 3 and len(color2) >= 3:
        return (abs(color1[0] - color2[0]) < max_diff and 
                abs(color1[1] - color2[1]) < max_diff and 
                abs(color1[2] - color2[2]) < max_diff)
    return False

def find_text_bounds_in_image(img: Image.Image) -> Tuple[int, int, int, int]:
    """
    Find text bounds in rendered image by analyzing pixels
    Similar to NikseBitmap.CalcTopCropping, CalcBottomCropping, etc.
    """
    width, height = img.size
    pixels = img.load()
    
    # Find top bound (first non-transparent row)
    top = 0
    for y in range(height):
        has_content = False
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if a > 10:  # Non-transparent pixel
                has_content = True
                break
        if has_content:
            top = y
            break
    
    # Find bottom bound (last non-transparent row)
    bottom = height - 1
    for y in range(height - 1, -1, -1):
        has_content = False
        for x in range(width):
            r, g, b, a = pixels[x, y]
            if a > 10:  # Non-transparent pixel
                has_content = True
                break
        if has_content:
            bottom = y
            break
    
    # Find left bound (first non-transparent column)
    left = 0
    for x in range(width):
        has_content = False
        for y in range(height):
            r, g, b, a = pixels[x, y]
            if a > 10:  # Non-transparent pixel
                has_content = True
                break
        if has_content:
            left = x
            break
    
    # Find right bound (last non-transparent column)
    right = width - 1
    for x in range(width - 1, -1, -1):
        has_content = False
        for y in range(height):
            r, g, b, a = pixels[x, y]
            if a > 10:  # Non-transparent pixel
                has_content = True
                break
        if has_content:
            right = x
            break
    
    return left, top, right + 1, bottom + 1

def estimate_text_bounds_simple(text: str, font_size: int, video_width: int, video_height: int, alignment: int) -> Tuple[int, int, int, int]:
    """
    Simple fallback text bounds estimation
    Based on character count and font size
    """
    # Clean text from ASS tags
    clean_text = re.sub(r'\{[^}]*\}', '', text)
    
    # Split into lines
    lines = clean_text.replace("\\N", "\n").split("\n")
    line_count = len([line for line in lines if line.strip()])
    
    if line_count == 0:
        return 0, 0, 0, 0
    
    # Estimate character width (improved approximation based on reference analysis)
    char_width = font_size * 0.25  # More accurate character width based on reference
    char_height = font_size * 1.1  # Line height
    
    # Find longest line
    max_line_length = 0
    for line in lines:
        if line.strip():
            max_line_length = max(max_line_length, len(line.strip()))
    
    # Calculate text dimensions
    text_width = int(max_line_length * char_width)
    text_height = int(line_count * char_height)
    
    # Apply reasonable limits
    max_width = int(video_width * 0.85)
    text_width = min(text_width, max_width)
    
    # Ensure minimum size
    min_width = int(font_size * 2)
    text_width = max(text_width, min_width)
    
    # Calculate position based on alignment
    # Since margin is now handled in ASS style, we position text at edges
    if alignment in [1, 4, 7]:  # left alignments
        text_x = 0
    elif alignment in [3, 6, 9]:  # right alignments
        text_x = video_width - text_width
    else:  # center alignments (2, 5, 8)
        text_x = (video_width - text_width) // 2
    
    if alignment in [1, 2, 3]:  # bottom alignments
        text_y = video_height - text_height
    elif alignment in [4, 5, 6]:  # middle alignments
        text_y = (video_height - text_height) // 2
    else:  # top alignments (7, 8, 9)
        text_y = 0
    
    return text_x, text_y, text_x + text_width, text_y + text_height

def generate_rounded_rectangle_path(width: int, height: int, radius: int) -> str:
    """Generate ASS path for rounded rectangle"""
    # Clamp radius to prevent overflow
    r = min(min(width, height) // 2, radius)
    
    # Generate path using relative coordinates
    return (
        f"m 0 0 "  # Move to start
        f"l {width - 2*r} 0 "  # Top edge
        f"b {r} 0 {r} 0 {r} {r} "  # Top-right corner
        f"l 0 {height - 2*r} "  # Right edge
        f"b 0 {r} 0 {r} {-r} {r} "  # Bottom-right corner
        f"l {-width + 2*r} 0 "  # Bottom edge
        f"b {-r} 0 {-r} 0 {-r} {-r} "  # Bottom-left corner
        f"l 0 {-height + 2*r} "  # Left edge
        f"b 0 {-r} 0 {-r} {r} {-r}"  # Top-left corner
    )

def generate_shadow_tags() -> str:
    """Generate ASS shadow tags - only if shadow is enabled"""
    if not enable_shadow:
        return ""
    
    # Convert RGB to ASS color format (BGR)
    shadow_color = f"&H{shadow_color_rgb[2]:02X}{shadow_color_rgb[1]:02X}{shadow_color_rgb[0]:02X}"
    
    tags = []
    
    # Shadow color
    tags.append(f"\\4c{shadow_color}")
    
    # Shadow alpha/transparency
    if shadow_alpha < 255:
        tags.append(f"\\4a&H{shadow_alpha:02X}")
    
    # Shadow distance (basic depth)
    if shadow_distance > 0:
        tags.append(f"\\shad{shadow_distance}")
    
    # Shadow X and Y offsets (calculated from angle)
    if shadow_x_offset != 0:
        tags.append(f"\\xshad{shadow_x_offset}")
    
    if shadow_y_offset != 0:
        tags.append(f"\\yshad{shadow_y_offset}")
    
    return "{" + "".join(tags) + "}" if tags else ""

def create_background_event(text: str, start_time: str, end_time: str, 
                           video_width: int, video_height: int) -> Optional[Dict[str, Any]]:
    """Create background event"""
    if not enable_rounded_background:
        return None
    
    # Calculate text bounds using FFmpeg rendering (exactly like Subtitle Edit)
    # Since margin is now in the ASS style, we calculate bounds without margin
    text_x, text_y, text_right, text_bottom = measure_text_bounds_ffmpeg(
        text, font_name, font_size, video_width, video_height, text_alignment, 0  # No margin since it's in ASS style
    )
    
    # Apply the same margin that's in the ASS style to position background correctly
    if text_alignment in [1, 2, 3]:  # bottom alignments
        # For bottom alignments, margin pushes text up from bottom
        text_y = text_y - margin
        text_bottom = text_bottom - margin
    elif text_alignment in [1, 4, 7]:  # left alignments
        text_x = text_x + margin
        text_right = text_right + margin
    elif text_alignment in [3, 6, 9]:  # right alignments
        text_x = text_x - margin
        text_right = text_right - margin
    elif text_alignment in [7, 8, 9]:  # top alignments
        text_y = text_y + margin
        text_bottom = text_bottom + margin
    
    # Add background padding (internal to background)
    bg_left = text_x - background_padding_px
    bg_top = text_y - background_padding_px
    bg_right = text_right + background_padding_px
    bg_bottom = text_bottom + background_padding_px
    
    # Clamp to video bounds
    bg_left = max(0, bg_left)
    bg_top = max(0, bg_top)
    bg_right = min(video_width - 1, bg_right)
    bg_bottom = min(video_height - 1, bg_bottom)
    
    # Generate rounded rectangle path
    width = bg_right - bg_left
    height = bg_bottom - bg_top
    
    if width <= 0 or height <= 0:
        return None
    
    path = generate_rounded_rectangle_path(width, height, background_radius_px)
    
    # Create ASS drawing command - exactly like Subtitle Edit's GenerateBackgroundBox
    if background_radius_px <= 0:
        # Square corners: simple rectangle with absolute coordinates (exactly like Subtitle Edit)
        draw_text = f"{{\\p1}}m {bg_left} {bg_top} l {bg_right} {bg_top} {bg_right} {bg_bottom} {bg_left} {bg_bottom}{{\\p0}}"
    else:
        # Rounded corners: absolute coordinates with bezier curves (exactly like Subtitle Edit)
        # Adjust coordinates for radius (like Subtitle Edit does)
        x = bg_left + background_radius_px
        y = bg_top
        right = bg_right - background_radius_px
        bottom = bg_bottom
        
        # Generate rounded rectangle with absolute coordinates (exactly like Subtitle Edit)
        draw_text = f"{{\\p1}}m {x} {y} b {x - background_radius_px} {y} {x - background_radius_px} {y} {x - background_radius_px} {y + background_radius_px} l {x - background_radius_px} {bottom - background_radius_px} b {x - background_radius_px} {bottom} {x - background_radius_px} {bottom}  {x} {bottom} l {right} {bottom} b {right + background_radius_px} {bottom} {right + background_radius_px} {bottom} {right + background_radius_px} {bottom - background_radius_px} l {right + background_radius_px} {bottom - background_radius_px} {right + background_radius_px} {y + background_radius_px} b {right + background_radius_px} {y} {right + background_radius_px} {y} {right} {y} l  {x} {y}{{\\p0}}"
    
    return {
        'text': draw_text,
        'start': start_time,
        'end': end_time,
        'style': 'SE-box-bg',
        'layer': -11893  # Use same layer as Subtitle Edit reference
    }

def get_video_info(video_file: str) -> Dict[str, Any]:
    """Get video information using ffprobe"""
    cmd = [
        "ffprobe", "-v", "quiet", "-print_format", "json", 
        "-show_streams", "-show_format", video_file
    ]
    
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, check=True)
        data = json.loads(result.stdout)
        
        # Find video stream
        video_stream = None
        for stream in data.get('streams', []):
            if stream.get('codec_type') == 'video':
                video_stream = stream
                break
        
        if not video_stream:
            raise ValueError("No video stream found")
        
        return {
            'width': int(video_stream.get('width', 1920)),
            'height': int(video_stream.get('height', 1080)),
            'fps': eval(video_stream.get('r_frame_rate', '30/1')),
            'codec_name': video_stream.get('codec_name', 'libx264'),
            'profile': video_stream.get('profile', 'high'),
            'level': video_stream.get('level', '4.1'),
            'pix_fmt': video_stream.get('pix_fmt', 'yuv420p'),
            'bit_rate': video_stream.get('bit_rate'),
            'color_range': video_stream.get('color_range', 'tv'),
            'color_space': video_stream.get('color_space', 'bt709'),
            'color_transfer': video_stream.get('color_transfer', 'bt709'),
            'color_primaries': video_stream.get('color_primaries', 'bt709'),
        }
    except Exception as e:
        print(f"Error getting video info: {e}")
        # Return default values
        return {
            'width': 1920,
            'height': 1080,
            'fps': 30.0,
            'codec_name': 'libx264',
            'profile': 'high',
            'level': '4.1',
            'pix_fmt': 'yuv420p',
            'bit_rate': None,
            'color_range': 'tv',
            'color_space': 'bt709',
            'color_transfer': 'bt709',
            'color_primaries': 'bt709',
        }

def create_ass_header(video_width: int, video_height: int) -> str:
    """Create ASS header with proper PlayResX/PlayResY settings"""
    return f"""[Script Info]
    ; This is an Advanced Sub Station Alpha v4+ script.
    Title: Generated by Python ASS Converter
    ScriptType: v4.00+
    PlayResX: {video_width}
    PlayResY: {video_height}
    PlayDepth: 0
    ScaledBorderAndShadow: Yes

    [V4+ Styles]
    Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
    Style: Default,{font_name},{font_size},&H00FFFFFF,&H000000FF,&H00000000,&H80000000,{1 if bold else 0},0,0,0,100,100,0,0,1,0,5,{text_alignment},0,0,{margin},1
    Style: SE-box-bg,Arial,20,&H{background_transparent:02X}{background_color_rgb[2]:02X}{background_color_rgb[1]:02X}{background_color_rgb[0]:02X},&H000000FF,&H00000000,&H80000000,0,0,0,0,100,100,0,0,1,0,0,7,0,0,0,1

    [Events]
    Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text"""

def process_subtitles():
    """Main processing function"""
    print("Starting ASS subtitle conversion...")
    
    # Show shadow settings
    if enable_shadow:
        print(f"Shadow enabled: Color={shadow_color_rgb}, Angle={shadow_angle}°, Distance={shadow_distance}px")
        print(f"Calculated offsets: X={shadow_x_offset}px, Y={shadow_y_offset}px")
    else:
        print("Shadow disabled - using normal text rendering")
    
    # Get video information
    print("Getting video information...")
    video_info = get_video_info(video_input)
    print(f"Video: {video_info['width']}x{video_info['height']} @ {video_info['fps']}fps")
    
    # Load SRT subtitles
    print("Loading SRT subtitles...")
    subtitles = parse_srt_file(input_subtitle_file)
    print(f"Loaded {len(subtitles)} subtitle entries")
    
    if not subtitles:
        print("No subtitles loaded!")
        return False
    
    # Create ASS header
    ass_header = create_ass_header(video_info['width'], video_info['height'])
    
    # Process each subtitle
    print("Processing subtitles...")
    ass_events = []
    
    for i, subtitle in enumerate(subtitles):
        print(f"Processing subtitle {i+1}: '{subtitle['text'][:50]}...'")
        
        # Create background event
        bg_event = create_background_event(
            subtitle['text'], 
            subtitle['start'],
            subtitle['end'],
            video_info['width'], 
            video_info['height']
        )
        
        if bg_event:
            ass_events.append(bg_event)
        
        # Create text event with shadow
        shadow_tags = generate_shadow_tags()
        # Convert newlines to ASS format (\N)
        text_with_newlines = subtitle['text'].replace('\n', '\\N')
        text_with_shadow = f"{shadow_tags}{text_with_newlines}" if shadow_tags else text_with_newlines
        
        text_event = {
            'text': text_with_shadow,
            'start': subtitle['start'],
            'end': subtitle['end'],
            'style': 'Default',
            'layer': 0
        }
        ass_events.append(text_event)
    
    # Create ASS file
    print("Creating ASS file...")
    ass_content = ass_header + "\n\n"
    
    # Sort events by start time
    ass_events.sort(key=lambda x: x['start'])
    
    for event in ass_events:
        ass_content += f"Dialogue: {event['layer']},{event['start']},{event['end']},{event['style']},,0,0,0,,{event['text']}\n"
    
    # Write ASS file
    with open(subtitle_file, 'w', encoding='utf-8') as f:
        f.write(ass_content)
    
    print(f"ASS file created: {subtitle_file}")
    
    # Create FFmpeg command with original video settings preservation
    print("Creating FFmpeg command...")
    print("Original video info:")
    for key, value in video_info.items():
        print(f"  {key}: {value}")
    
    ffmpeg_cmd = [
        "ffmpeg",
        "-i", video_input,
        "-filter_complex", f"[0:v]ass={subtitle_file}:fontsdir=./fonts[final]",
        "-map", "[final]",
        "-map", "0:a?",
        
        # ✅ USE EXACT ORIGINAL VIDEO SETTINGS
        "-c:v", video_info['codec_name'],  # Same codec
        "-profile:v", video_info['profile'],  # Same profile
        "-level", str(video_info['level']),  # Same level
        "-pix_fmt", video_info['pix_fmt'],  # Same pixel format
        
        # Color settings (important for quality)
        "-color_range", video_info['color_range'],
        "-colorspace", video_info['color_space'],
        "-color_trc", video_info['color_transfer'],
        "-color_primaries", video_info['color_primaries'],
    ]
    
    # Add bitrate if available
    if video_info['bit_rate']:
        bitrate_kbps = f"{int(int(video_info['bit_rate']) / 1000)}k"
        ffmpeg_cmd.extend([
            "-b:v", bitrate_kbps,
            "-maxrate", bitrate_kbps,
            "-bufsize", f"{int(int(video_info['bit_rate']) / 500000)}M"
        ])
        print(f"Using original bitrate: {bitrate_kbps}")
    else:
        # Fallback to high quality if bitrate unavailable
        ffmpeg_cmd.extend(["-crf", "15", "-preset", "medium"])
        print("Using CRF 15 (high quality fallback)")
    
    # Frame rate
    if video_info['fps']:
        ffmpeg_cmd.extend(["-r", str(video_info['fps'])])
    
    # Audio copy
    ffmpeg_cmd.extend([
        "-c:a", "copy",  # Copy audio exactly
        "-avoid_negative_ts", "make_zero",
        "-movflags", "+faststart",  # Optimize for streaming
        "-y",
        video_output
    ])
    
    print("Running FFmpeg...")
    print("Command:", " ".join(ffmpeg_cmd))
    
    try:
        subprocess.run(ffmpeg_cmd, check=True)
        print(f"✅ Success! Output video: {video_output}")
        
        # Verify output quality
        print("Verifying output quality...")
        verify_quality(video_input, video_output)
        
        return True
    except subprocess.CalledProcessError as e:
        print(f"❌ FFmpeg error: {e}")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

def verify_quality(original_file: str, output_file: str):
    """Verify that output maintains original quality"""
    try:
        # Get original video info
        original_info = get_video_info(original_file)
        output_info = get_video_info(output_file)
        
        print(f"Original: {original_info['width']}x{original_info['height']} @ {original_info['fps']}fps")
        print(f"Output:   {output_info['width']}x{output_info['height']} @ {output_info['fps']}fps")
        
        # Check if dimensions match
        if (original_info['width'] == output_info['width'] and 
            original_info['height'] == output_info['height'] and
            abs(original_info['fps'] - output_info['fps']) < 0.1):
            print("✅ Quality preserved: Resolution and frame rate match")
        else:
            print("⚠️  Warning: Resolution or frame rate mismatch")
        
        # Check bitrate preservation
        if original_info['bit_rate'] and output_info['bit_rate']:
            original_bitrate = int(original_info['bit_rate'])
            output_bitrate = int(output_info['bit_rate'])
            bitrate_ratio = output_bitrate / original_bitrate
            
            if 0.9 <= bitrate_ratio <= 1.2:  # Within 20% of original
                print(f"✅ Bitrate preserved: {original_bitrate//1000}k → {output_bitrate//1000}k ({bitrate_ratio:.2f}x)")
            else:
                print(f"⚠️  Bitrate changed: {original_bitrate//1000}k → {output_bitrate//1000}k ({bitrate_ratio:.2f}x)")
        
        # Check file size
        import os
        original_size = os.path.getsize(original_file) / (1024*1024)  # MB
        new_size = os.path.getsize(output_file) / (1024*1024)  # MB
        size_diff = new_size - original_size
        
        print(f"Original file: {original_size:.1f} MB")
        print(f"New file: {new_size:.1f} MB")
        print(f"Size difference: {size_diff:+.1f} MB")
        
    except Exception as e:
        print(f"⚠️  Could not verify quality: {e}")

if __name__ == "__main__":
    print("ASS Subtitle Converter - Based on Subtitle Edit")
    print("=" * 50)
    
    # Check if required files exist
    if not os.path.exists(video_input):
        print(f"❌ Video file not found: {video_input}")
        sys.exit(1)
    
    if not os.path.exists(input_subtitle_file):
        print(f"❌ Subtitle file not found: {input_subtitle_file}")
        sys.exit(1)
    
    if not os.path.exists(font_dir):
        print(f"❌ Font directory not found: {font_dir}")
        sys.exit(1)
    
    # Run the conversion
    success = process_subtitles()
    
    if success:
        print("\n🎉 Conversion completed successfully!")
    else:
        print("\n💥 Conversion failed!")
        sys.exit(1)
