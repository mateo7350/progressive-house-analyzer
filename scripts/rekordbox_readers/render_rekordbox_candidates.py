"""Render controlled BLUE and 3BAND candidates from extracted rekordbox ANLZ data.

This is an offline research tool. It does not import or modify product code.
All individual waveform images are exactly 1200 x 48 pixels.
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
from PIL import Image, ImageDraw


WIDTH = 1200
HEIGHT = 48
DETAIL_GROUP_SIZE = 50
BACKGROUND = (16, 18, 21)

BLUE_PREVIEW_NORMAL = (43, 89, 255)
BLUE_PREVIEW_INTENSE = (116, 246, 244)
BLUE_DETAIL_COLORS = (
    (0, 104, 144),
    (0, 136, 176),
    (0, 168, 232),
    (0, 184, 216),
    (120, 184, 216),
    (136, 192, 232),
    (136, 192, 232),
    (200, 224, 232),
)

THREE_LOW = (32, 83, 217)
THREE_LOW_MID = (169, 107, 39)
THREE_MID = (242, 170, 60)
THREE_HIGH = (255, 255, 255)


def java_round(values):
    return np.floor(np.asarray(values, dtype=np.float64) + 0.5).astype(np.int32)


def save_rgb(path: Path, pixels: np.ndarray):
    assert pixels.shape == (HEIGHT, WIDTH, 3), pixels.shape
    Image.fromarray(pixels.astype(np.uint8), mode="RGB").save(path)


def scale_nearest(source: np.ndarray, width=WIDTH, height=HEIGHT):
    image = Image.fromarray(source.astype(np.uint8), mode="RGB")
    return np.asarray(image.resize((width, height), Image.Resampling.NEAREST)).copy()


def render_blue_pwav_beatlink(blue_preview):
    """Beat Link WaveformPreview: natural raster at maxHeight, then scale image."""
    max_height = max(int(np.max(blue_preview[:, 0])), 1)
    image = np.tile(BACKGROUND, (max_height, len(blue_preview), 1))
    for segment, (height, whiteness) in enumerate(blue_preview):
        color = BLUE_PREVIEW_INTENSE if whiteness >= 5 else BLUE_PREVIEW_NORMAL
        image[max_height - int(height):max_height, segment] = color
    return scale_nearest(image)


def detail_groups(values):
    assert len(values) == WIDTH * DETAIL_GROUP_SIZE
    return values.reshape(WIDTH, DETAIL_GROUP_SIZE, values.shape[1])


def render_blue_detail(blue_detail, reducer):
    """Beat Link BLUE detail color/geometry with a controlled height reducer."""
    groups = detail_groups(blue_detail)
    if reducer == "average":
        heights = np.floor(np.mean(groups[:, :, 0], axis=1)).astype(np.int32)
    elif reducer == "maximum":
        heights = np.max(groups[:, :, 0], axis=1).astype(np.int32)
    elif reducer == "percentile_90_nearest":
        heights = np.percentile(groups[:, :, 0], 90, axis=1, method="nearest").astype(np.int32)
    else:
        raise ValueError(reducer)

    # WaveformDetail.segmentColor averages the 3-bit intensity with integer division.
    whiteness = np.floor(np.mean(groups[:, :, 1], axis=1)).astype(np.int32)
    axis = HEIGHT // 2
    component_max_height = axis - 1
    pixels = np.tile(BACKGROUND, (HEIGHT, WIDTH, 1))
    display_heights = heights * component_max_height // 31
    for x, (display_height, intensity) in enumerate(zip(display_heights, whiteness)):
        y0 = max(0, axis - int(display_height))
        y1 = min(HEIGHT - 1, axis + int(display_height))
        pixels[y0:y1 + 1, x] = BLUE_DETAIL_COLORS[intensity]
    return pixels


def render_blue_detail_unilateral(blue_detail, reducer):
    """Use PWV3 detail data as a lower-baseline, unilateral overview source."""
    groups = detail_groups(blue_detail)
    if reducer == "average":
        heights = np.floor(np.mean(groups[:, :, 0], axis=1)).astype(np.int32)
    elif reducer == "maximum":
        heights = np.max(groups[:, :, 0], axis=1).astype(np.int32)
    elif reducer == "percentile_90_nearest":
        heights = np.percentile(groups[:, :, 0], 90, axis=1, method="nearest").astype(np.int32)
    else:
        raise ValueError(reducer)

    whiteness = np.floor(np.mean(groups[:, :, 1], axis=1)).astype(np.int32)
    baseline = HEIGHT
    usable_height = HEIGHT - 1
    pixels = np.tile(BACKGROUND, (HEIGHT, WIDTH, 1))
    display_heights = heights * usable_height // 31
    for x, (display_height, intensity) in enumerate(zip(display_heights, whiteness)):
        if display_height > 0:
            pixels[baseline - int(display_height):baseline, x] = BLUE_DETAIL_COLORS[intensity]
    return pixels


def render_blue_from_pwv4(rgb_preview):
    """Experimental jan2000 PWV4-to-BLUE reconstruction from dysentery issue #9."""
    natural_height = 128
    image = np.tile(BACKGROUND, (natural_height, len(rgb_preview), 1))
    for x, entry in enumerate(rgb_preview):
        d2, d3, d4, d5 = (int(value) & 0x7F for value in entry[2:6])
        back_height = max(d2, d3, d4)
        front_height = d5
        back_127 = np.array((95 - d2, 95 - d2 * 0.5, 95 - d2 * 0.25))
        front_127 = back_127 + 32
        back_color = np.rint(np.clip(back_127, 0, 127) * 255 / 127).astype(np.uint8)
        front_color = np.rint(np.clip(front_127, 0, 127) * 255 / 127).astype(np.uint8)
        image[natural_height - back_height:natural_height, x] = back_color
        image[natural_height - front_height:natural_height, x] = front_color
    return scale_nearest(image)


def render_three_pwv6_beatlink(three_preview):
    """Beat Link WaveformPreview cumulative PWV6 layers."""
    mid, high, low = three_preview.T
    low_height = java_round(low * 0.49)
    mid_height = java_round(low * 0.49 + mid * 0.32)
    high_height = java_round(low * 0.49 + mid * 0.32 + high * 0.25)
    max_height = max(int(np.max(np.column_stack((low_height, mid_height, high_height)))), 1)
    image = np.tile(BACKGROUND, (max_height, len(three_preview), 1))
    for x in range(len(three_preview)):
        for value, color in (
            (high_height[x], THREE_HIGH),
            (mid_height[x], THREE_MID),
            (low_height[x], THREE_LOW),
        ):
            image[max_height - int(value):max_height, x] = color
    return scale_nearest(image)


def reduce_three_detail(three_detail, reducer):
    groups = detail_groups(three_detail)
    factors = np.array((0.30, 0.06, 0.40))  # input byte order: MID, HIGH, LOW
    if reducer == "beatlink_detail":
        # Literal WaveformDetail: transform each sample, sum, integer-divide by scale.
        transformed = java_round(groups * factors)
        return np.floor(np.mean(transformed, axis=1)).astype(np.int32)
    if reducer == "average_raw":
        raw = np.mean(groups, axis=1)
    elif reducer == "maximum_raw":
        raw = np.max(groups, axis=1)
    elif reducer == "percentile_90_raw_nearest":
        raw = np.percentile(groups, 90, axis=1, method="nearest")
    else:
        raise ValueError(reducer)
    return java_round(raw * factors)


def draw_symmetric_column(pixels, x, axis, height, color):
    y0 = max(0, axis - int(height))
    y1 = min(HEIGHT - 1, axis + int(height))
    pixels[y0:y1 + 1, x] = color


def render_three_detail(three_detail, reducer):
    """Literal WaveformDetailComponent LOW/MID overlap and HIGH overlay."""
    reduced = reduce_three_detail(three_detail, reducer)
    axis = HEIGHT // 2
    pixels = np.tile(BACKGROUND, (HEIGHT, WIDTH, 1))
    for x, (mid_height, high_height, low_height) in enumerate(reduced):
        if low_height > mid_height:
            draw_symmetric_column(pixels, x, axis, low_height, THREE_LOW)
            draw_symmetric_column(pixels, x, axis, mid_height, THREE_LOW_MID)
        else:
            if low_height != mid_height:
                draw_symmetric_column(pixels, x, axis, mid_height, THREE_MID)
            draw_symmetric_column(pixels, x, axis, low_height, THREE_LOW_MID)
        draw_symmetric_column(pixels, x, axis, high_height, THREE_HIGH)
    return pixels


def contact_sheet(path, rows):
    label_height = 20
    sheet = Image.new("RGB", (WIDTH, len(rows) * (label_height + HEIGHT)), BACKGROUND)
    draw = ImageDraw.Draw(sheet)
    for row, (label, pixels) in enumerate(rows):
        top = row * (label_height + HEIGHT)
        draw.text((7, top + 4), label, fill=(205, 211, 220))
        sheet.paste(Image.fromarray(pixels.astype(np.uint8), mode="RGB"), (0, top + label_height))
    sheet.save(path)


def metadata():
    common = {
        "output_size_px": [WIDTH, HEIGHT],
        "duration_seconds": 400,
        "timeline": "linear 0:00 to 6:40",
        "background_rgb": list(BACKGROUND),
        "playhead": None,
        "played_alpha": None,
        "grid": None,
    }
    return {
        "common": common,
        "variants": {
            "blue_pwav_beatlink.png": {
                "source_tag": "PWAV", "source_entries": 400, "source_entries_per_second": 1,
                "downsampling": "none; 400-column natural raster scaled nearest-neighbor to 1200",
                "height_transform": "height = raw & 0x1f; natural raster height = global maxHeight",
                "color_transform": "Beat Link NORMAL_COLOR or INTENSE_COLOR when whiteness >= 5",
                "compositing": "one unilateral column from lower baseline",
                "status": "documented Beat Link WaveformPreview reproduction",
            },
            "blue_pwv3_average.png": {
                "source_tag": "PWV3", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "50 consecutive entries; integer mean height",
                "height_transform": "Beat Link detail height scaled from 0..31 to 23 px around center axis",
                "color_transform": "integer mean whiteness, then Beat Link WaveformDetail COLOR_MAP",
                "compositing": "symmetric detail column around y=24",
                "status": "documented Beat Link detail reduction and renderer",
            },
            "blue_pwv3_max.png": {
                "source_tag": "PWV3", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "50 consecutive entries; maximum height; integer mean whiteness",
                "height_transform": "Beat Link detail component scale after experimental maximum reducer",
                "color_transform": "Beat Link WaveformDetail COLOR_MAP",
                "compositing": "symmetric detail column around y=24",
                "status": "experimental downsampling control",
            },
            "blue_pwv3_percentile.png": {
                "source_tag": "PWV3", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "50 consecutive entries; 90th percentile height using nearest sample; integer mean whiteness",
                "height_transform": "Beat Link detail component scale after experimental P90 reducer",
                "color_transform": "Beat Link WaveformDetail COLOR_MAP",
                "compositing": "symmetric detail column around y=24",
                "status": "experimental downsampling control",
            },
            "blue_from_pwv4.png": {
                "source_tag": "PWV4", "source_entries": 1200, "source_entries_per_second": 3,
                "downsampling": "none",
                "height_transform": "jan2000 reconstruction: back=max(d2,d3,d4), front=d5, natural height 128",
                "color_transform": "back=(95-d2,95-.5*d2,95-.25*d2), front=back+32; clip 0..127 then map to 0..255",
                "compositing": "front layer over back layer from lower baseline",
                "status": "experimental published reverse-engineering reconstruction; not a settled Beat Link/Pioneer formula",
            },
            "blue_pwv3_average_unilateral.png": {
                "source_tag": "PWV3", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "50 consecutive entries; integer mean height",
                "height_transform": "height 0..31 mapped to 0..47 px from lower baseline",
                "color_transform": "integer mean whiteness, then Beat Link WaveformDetail COLOR_MAP",
                "compositing": "unilateral column growing upward from y=48; no mirrored axis",
                "status": "experimental PWV3-as-overview geometry; documented average/color reduction",
            },
            "blue_pwv3_max_unilateral.png": {
                "source_tag": "PWV3", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "50 consecutive entries; maximum height; integer mean whiteness",
                "height_transform": "height 0..31 mapped to 0..47 px from lower baseline",
                "color_transform": "integer mean whiteness, then Beat Link WaveformDetail COLOR_MAP",
                "compositing": "unilateral column growing upward from y=48; no mirrored axis",
                "status": "experimental PWV3-as-overview geometry and maximum reducer",
            },
            "blue_pwv3_p90_unilateral.png": {
                "source_tag": "PWV3", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "50 consecutive entries; 90th percentile height using nearest sample; integer mean whiteness",
                "height_transform": "height 0..31 mapped to 0..47 px from lower baseline",
                "color_transform": "integer mean whiteness, then Beat Link WaveformDetail COLOR_MAP",
                "compositing": "unilateral column growing upward from y=48; no mirrored axis",
                "status": "experimental PWV3-as-overview geometry and P90 reducer",
            },
            "threeband_pwv6_beatlink.png": {
                "source_tag": "PWV6", "source_entries": 1200, "source_entries_per_second": 3,
                "downsampling": "none",
                "height_transform": "Beat Link cumulative preview: LOW=.49L; MID=.49L+.32M; HIGH=.49L+.32M+.25H with Java rounding",
                "color_transform": "Beat Link ThreeBandLayer LOW/MID/HIGH colors",
                "compositing": "same lower baseline; draw HIGH, then MID, then LOW",
                "status": "documented Beat Link WaveformPreview reproduction",
            },
            "threeband_pwv7_beatlink_detail.png": {
                "source_tag": "PWV7", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "literal Beat Link scale=50: transform each entry, then integer mean",
                "height_transform": "LOW=round(.40L), MID=round(.30M), HIGH=round(.06H)",
                "color_transform": "Beat Link ThreeBandLayer colors including LOW_AND_MID brown",
                "compositing": "symmetric same-axis detail; larger LOW/MID, overlap, then HIGH overlay",
                "status": "documented Beat Link WaveformDetail reproduction",
            },
            "threeband_pwv7_average_raw.png": {
                "source_tag": "PWV7", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "independent arithmetic mean of raw MID/HIGH/LOW over 50 entries",
                "height_transform": "apply Beat Link detail .30/.06/.40 after raw reduction",
                "color_transform": "Beat Link ThreeBandLayer colors",
                "compositing": "Beat Link symmetric same-axis detail composition",
                "status": "experimental reducer; documented height/compositing",
            },
            "threeband_pwv7_max_raw.png": {
                "source_tag": "PWV7", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "independent maximum raw MID/HIGH/LOW over 50 entries",
                "height_transform": "apply Beat Link detail .30/.06/.40 after raw reduction",
                "color_transform": "Beat Link ThreeBandLayer colors",
                "compositing": "Beat Link symmetric same-axis detail composition",
                "status": "experimental reducer; documented height/compositing",
            },
            "threeband_pwv7_percentile_raw.png": {
                "source_tag": "PWV7", "source_entries": 60000, "source_entries_per_second": 150,
                "downsampling": "independent 90th percentile raw MID/HIGH/LOW over 50 entries using nearest sample",
                "height_transform": "apply Beat Link detail .30/.06/.40 after raw reduction",
                "color_transform": "Beat Link ThreeBandLayer colors",
                "compositing": "Beat Link symmetric same-axis detail composition",
                "status": "experimental reducer; documented height/compositing",
            },
        },
        "sources": {
            "beat_link_preview": "WaveformPreview.segmentHeight/segmentColor and WaveformPreviewComponent.updateWaveform",
            "beat_link_detail": "WaveformDetail.segmentHeight/segmentColor and WaveformDetailComponent.paintComponent",
            "pwv4_blue_experiment": "Deep-Symmetry/dysentery issue #9 by jan2000",
        },
    }


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--input", type=Path, default=Path("output/rekordbox_reference/rekordbox_waveforms.json"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/rekordbox_reference"))
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)
    reference = json.loads(args.input.read_text(encoding="utf-8"))

    assert reference["duration"] == 400.0
    blue_preview = np.asarray(reference["blue_preview"], dtype=np.int32)
    blue_detail = np.asarray(reference["blue_detail"], dtype=np.int32)
    rgb_preview = np.asarray(reference["rgb_preview"], dtype=np.int32)
    three_preview = np.asarray(reference["three_band_preview"], dtype=np.int32)
    three_detail = np.asarray(reference["three_band_detail"], dtype=np.int32)
    assert blue_preview.shape == (400, 2)
    assert blue_detail.shape == (60000, 2)
    assert rgb_preview.shape == (1200, 6)
    assert three_preview.shape == (1200, 3)
    assert three_detail.shape == (60000, 3)

    blue = [
        ("PWAV / Beat Link", "blue_pwav_beatlink.png", render_blue_pwav_beatlink(blue_preview)),
        ("PWV3 / Average", "blue_pwv3_average.png", render_blue_detail(blue_detail, "average")),
        ("PWV3 / Max", "blue_pwv3_max.png", render_blue_detail(blue_detail, "maximum")),
        ("PWV3 / P90", "blue_pwv3_percentile.png", render_blue_detail(blue_detail, "percentile_90_nearest")),
        ("PWV4 / Blue reconstruction", "blue_from_pwv4.png", render_blue_from_pwv4(rgb_preview)),
    ]
    blue_unilateral = [
        ("PWAV / Beat Link", "blue_pwav_beatlink.png", blue[0][2]),
        ("PWV3 / Average unilateral", "blue_pwv3_average_unilateral.png", render_blue_detail_unilateral(blue_detail, "average")),
        ("PWV3 / Max unilateral", "blue_pwv3_max_unilateral.png", render_blue_detail_unilateral(blue_detail, "maximum")),
        ("PWV3 / P90 unilateral", "blue_pwv3_p90_unilateral.png", render_blue_detail_unilateral(blue_detail, "percentile_90_nearest")),
        ("PWV4 / Blue reconstruction", "blue_from_pwv4.png", blue[4][2]),
    ]
    three = [
        ("PWV6 / Beat Link Preview", "threeband_pwv6_beatlink.png", render_three_pwv6_beatlink(three_preview)),
        ("PWV7 / Beat Link Detail", "threeband_pwv7_beatlink_detail.png", render_three_detail(three_detail, "beatlink_detail")),
        ("PWV7 / Average", "threeband_pwv7_average_raw.png", render_three_detail(three_detail, "average_raw")),
        ("PWV7 / Max", "threeband_pwv7_max_raw.png", render_three_detail(three_detail, "maximum_raw")),
        ("PWV7 / P90", "threeband_pwv7_percentile_raw.png", render_three_detail(three_detail, "percentile_90_raw_nearest")),
    ]
    for _label, filename, pixels in blue + blue_unilateral[1:4] + three:
        save_rgb(args.output_dir / filename, pixels)
    contact_sheet(args.output_dir / "blue_candidates.png", [(label, pixels) for label, _filename, pixels in blue])
    contact_sheet(args.output_dir / "blue_unilateral_candidates.png", [(label, pixels) for label, _filename, pixels in blue_unilateral])
    contact_sheet(args.output_dir / "threeband_candidates.png", [(label, pixels) for label, _filename, pixels in three])
    (args.output_dir / "candidate_renderers.json").write_text(
        json.dumps(metadata(), indent=2), encoding="utf-8"
    )
    print(f"Generated {len(blue) + 3 + len(three)} candidates and 3 contact sheets in {args.output_dir}")


if __name__ == "__main__":
    main()
