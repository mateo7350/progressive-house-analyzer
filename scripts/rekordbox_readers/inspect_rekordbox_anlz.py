"""Inspect copied rekordbox ANLZ files and render their waveform ground truth.

This is a research utility, deliberately separate from the analyzer and frontend.
It only reads reference/rekordbox and writes under output/rekordbox_reference.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import struct
from dataclasses import asdict, dataclass
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np


WAVEFORM_TAGS = {"PWAV", "PWV2", "PWV3", "PWV4", "PWV5", "PWV6", "PWV7"}

TAG_INTERPRETATIONS = {
    "PWAV": "400-column classic BLUE preview; one byte per column: low 5 bits height, high 3 bits whiteness.",
    "PWV2": "100-column tiny BLUE preview; one byte per column, low 4 bits documented as height.",
    "PWV3": "Detailed BLUE waveform; one byte per 1/150 s: low 5 bits height, high 3 bits whiteness.",
    "PWV4": "RGB preview; six original bytes per column. Channels 3/4/5 contribute red/green/blue in the established Beat Link reconstruction; channels 0/1/2 also affect BLUE/luminance and remain partly uncertain.",
    "PWV5": "RGB detail; packed 16-bit column documented as 3-bit red, green, blue, 5-bit height, 2 unused bits. Recent independent work disputes the semantic band labels while agreeing on the packed fields.",
    "PWV6": "3BAND preview; three independent unsigned heights per column in MID, HIGH, LOW byte order.",
    "PWV7": "3BAND detail; three independent unsigned heights per 1/150 s in MID, HIGH, LOW byte order; documented drawing scale is nonlinear.",
}


@dataclass
class Tag:
    file: str
    name: str
    offset: int
    header_size: int
    size: int
    entry_bytes: int | None = None
    entry_count: int | None = None

    @property
    def data_offset(self):
        return self.offset + self.header_size


def u32(data, offset):
    return struct.unpack_from(">I", data, offset)[0]


def parse_file(path):
    data = path.read_bytes()
    if data[:4] != b"PMAI":
        raise ValueError(f"{path} is not an ANLZ PMAI file")
    file_header = u32(data, 4)
    declared_size = u32(data, 8)
    if declared_size != len(data):
        raise ValueError(f"{path}: declared size {declared_size} != actual {len(data)}")

    tags = []
    offset = file_header
    while offset < len(data):
        if offset + 12 > len(data):
            raise ValueError(f"{path}: truncated tag header at 0x{offset:x}")
        name = data[offset:offset + 4].decode("ascii", errors="replace")
        header_size = u32(data, offset + 4)
        size = u32(data, offset + 8)
        if header_size < 12 or size < header_size or offset + size > len(data):
            raise ValueError(f"{path}: invalid {name} section at 0x{offset:x}")

        entry_bytes = entry_count = None
        if name in {"PWV3", "PWV4", "PWV5", "PWV6", "PWV7"} and header_size >= 20:
            entry_bytes = u32(data, offset + 12)
            entry_count = u32(data, offset + 16)
        elif name in {"PWAV", "PWV2"}:
            entry_bytes = 1
            entry_count = size - header_size
        tags.append(Tag(path.name, name, offset, header_size, size, entry_bytes, entry_count))
        offset += size
    return data, tags


def payload(data, tag):
    end = tag.offset + tag.size
    return data[tag.data_offset:end]


def write_csv(path, header, rows):
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle)
        writer.writerow(header)
        writer.writerows(rows)


def reduce_columns(values, width, reducer=np.max):
    values = np.asarray(values)
    if len(values) <= width:
        return values
    edges = np.linspace(0, len(values), width + 1, dtype=int)
    return np.asarray([reducer(values[start:end], axis=0) for start, end in zip(edges[:-1], edges[1:])])


def save_blue(path, heights, whiteness, title):
    columns = reduce_columns(np.column_stack([heights, whiteness]), 2400)
    height = 160
    image = np.zeros((height, len(columns), 3), dtype=float)
    normal = np.array([43, 89, 255]) / 255
    intense = np.array([116, 246, 244]) / 255
    max_height = max(float(np.max(columns[:, 0])), 1.0)
    for x, (amplitude, white) in enumerate(columns):
        pixels = int(round(amplitude / max_height * (height - 1)))
        color = normal * (1 - white / 7) + intense * (white / 7)
        image[height - pixels:, x] = color
    plt.figure(figsize=(18, 2.3), facecolor="#0b0d10")
    plt.imshow(image, aspect="auto", interpolation="nearest")
    plt.title(title, color="white", fontsize=9)
    plt.axis("off")
    plt.tight_layout(pad=.3)
    plt.savefig(path, dpi=160, facecolor="#0b0d10")
    plt.close()


def save_rgb(path, components, heights, title):
    combined = np.column_stack([components, heights])
    columns = reduce_columns(combined, 2400)
    height = 160
    image = np.zeros((height, len(columns), 3), dtype=float)
    max_height = max(float(np.max(columns[:, 3])), 1.0)
    for x, column in enumerate(columns):
        amplitude = int(round(column[3] / max_height * (height - 1)))
        rgb = column[:3]
        rgb = rgb / max(float(np.max(rgb)), 1.0)
        image[height - amplitude:, x] = rgb
    plt.figure(figsize=(18, 2.3), facecolor="#0b0d10")
    plt.imshow(image, aspect="auto", interpolation="nearest")
    plt.title(title, color="white", fontsize=9)
    plt.axis("off")
    plt.tight_layout(pad=.3)
    plt.savefig(path, dpi=160, facecolor="#0b0d10")
    plt.close()


THREE_BAND_COLORS = {
    0: np.array([0, 0, 0]),
    1: np.array([0x00, 0x55, 0xE1]),       # low
    2: np.array([0xFF, 0xA6, 0x00]),       # mid
    3: np.array([0xB4, 0x69, 0x0A]),       # low + mid
    4: np.array([0xFF, 0xFF, 0xFF]),       # high
    5: np.array([0xD2, 0xDC, 0xFA]),       # low + high
    6: np.array([0xFF, 0xF0, 0xD7]),       # mid + high
    7: np.array([0xF5, 0xEB, 0xD7]),       # all
}


def save_three_band(path, bands, title, stacked):
    columns = reduce_columns(bands, 2400)
    height = 180
    image = np.zeros((height, len(columns), 3), dtype=np.uint8)
    if stacked:
        totals = np.sum(columns, axis=1)
        scale = (height - 1) / max(float(np.max(totals)), 1.0)
        colors = [THREE_BAND_COLORS[1], THREE_BAND_COLORS[2], THREE_BAND_COLORS[4]]
        for x, values in enumerate(columns):
            cursor = height
            for value, color in zip(values, colors):
                pixels = int(round(value * scale))
                image[max(0, cursor - pixels):cursor, x] = color
                cursor -= pixels
    else:
        max_band = max(float(np.max(columns)), 1.0)
        scale = (height - 1) / max_band
        for x, (low, mid, high) in enumerate(columns):
            limits = [int(round(low * scale)), int(round(mid * scale)), int(round(high * scale))]
            for y in range(max(limits)):
                state = (1 if y < limits[0] else 0) | (2 if y < limits[1] else 0) | (4 if y < limits[2] else 0)
                image[height - 1 - y, x] = THREE_BAND_COLORS[state]
    plt.figure(figsize=(18, 2.5), facecolor="#0b0d10")
    plt.imshow(image, aspect="auto", interpolation="nearest")
    plt.title(title, color="white", fontsize=9)
    plt.axis("off")
    plt.tight_layout(pad=.3)
    plt.savefig(path, dpi=160, facecolor="#0b0d10")
    plt.close()


def inspect_waveform(data, tag, output_dir, duration):
    raw = payload(data, tag)
    prefix = tag.name.lower()
    if tag.name in {"PWAV", "PWV2"}:
        values = np.frombuffer(raw, dtype=np.uint8)
        height_mask = 0x1F if tag.name == "PWAV" else 0x0F
        headers = ["index", "time", "raw", "height"]
        rows = ((i, i / (tag.entry_count / duration), int(value), int(value & height_mask))
                for i, value in enumerate(values))
        if tag.name == "PWAV":
            headers.append("whiteness")
            rows = ((i, i / (tag.entry_count / duration), int(value), int(value & height_mask), int(value >> 5))
                    for i, value in enumerate(values))
            save_blue(output_dir / "blue_pwav.png", values & 0x1F, values >> 5, "rekordbox BLUE ground truth — PWAV preview")
        write_csv(output_dir / f"{prefix}.csv", headers, rows)
        return
    if tag.entry_bytes is None or tag.entry_count is None:
        return
    expected = tag.entry_bytes * tag.entry_count
    if len(raw) < expected:
        raise ValueError(f"{tag.file}:{tag.name} payload {len(raw)} < declared {expected}")
    raw = raw[:expected]

    if tag.name == "PWV3":
        values = np.frombuffer(raw, dtype=np.uint8)
        heights = values & 0x1F
        whiteness = values >> 5
        write_csv(output_dir / f"{prefix}.csv", ["index", "time", "raw", "height", "whiteness"],
                  ((i, i / (tag.entry_count / duration), int(v), int(h), int(w))
                   for i, (v, h, w) in enumerate(zip(values, heights, whiteness))))
        save_blue(output_dir / "blue_pwv3.png", heights, whiteness, "rekordbox BLUE ground truth — PWV3")
    elif tag.name == "PWV4":
        values = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 6)
        write_csv(output_dir / f"{prefix}.csv", ["index", "time", "channel_0", "channel_1", "channel_2", "channel_3", "channel_4", "channel_5"],
                  ((i, i / (tag.entry_count / duration), *map(int, row)) for i, row in enumerate(values)))
        color_components = values[:, 3:6] & 0x7F
        heights = np.maximum.reduce([color_components[:, 0], color_components[:, 1], color_components[:, 2]])
        save_rgb(output_dir / "rgb_pwv4.png", color_components, heights, "rekordbox RGB ground truth — PWV4 preview")
    elif tag.name == "PWV5":
        words = np.frombuffer(raw, dtype=">u2").astype(np.uint16)
        red = (words >> 13) & 7
        green = (words >> 10) & 7
        blue = (words >> 7) & 7
        heights = (words >> 2) & 31
        write_csv(output_dir / f"{prefix}.csv", ["index", "time", "raw_word", "red_3bit", "green_3bit", "blue_3bit", "height_5bit", "unused_2bit"],
                  ((i, i / (tag.entry_count / duration), int(word), int(r), int(g), int(b), int(h), int(word & 3))
                   for i, (word, r, g, b, h) in enumerate(zip(words, red, green, blue, heights))))
        save_rgb(output_dir / "rgb_pwv5.png", np.column_stack([red, green, blue]), heights, "rekordbox RGB ground truth — PWV5 detail")
    elif tag.name in {"PWV6", "PWV7"}:
        values = np.frombuffer(raw, dtype=np.uint8).reshape(-1, 3)
        mid, high, low = values[:, 0], values[:, 1], values[:, 2]
        bands = np.column_stack([low, mid, high])
        write_csv(output_dir / f"{prefix}.csv", ["index", "time", "mid_height", "high_height", "low_height"],
                  ((i, i / (tag.entry_count / duration), int(m), int(h), int(l))
                   for i, (m, h, l) in enumerate(values)))
        if tag.name == "PWV6":
            save_three_band(output_dir / "three_band_pwv6.png", bands, "rekordbox 3BAND ground truth — PWV6 stacked preview", True)
        else:
            save_three_band(output_dir / "three_band_pwv7.png", bands, "rekordbox 3BAND ground truth — PWV7 same-axis detail", False)


def build_frontend_reference(parsed, tags, duration, hashes):
    """Build the frontend asset while preserving Pioneer preview and detail data."""
    result = {
        "schema_version": 2,
        "waveform_source": "rekordboxReference",
        "duration": duration,
        "detail_samples_per_second": 150,
        "detail_entry_count": 60000,
        "blue_preview_samples_per_second": 1,
        "blue_preview_entry_count": 400,
        "rgb_preview_samples_per_second": 3,
        "rgb_preview_entry_count": 1200,
        "three_band_preview_samples_per_second": 3,
        "three_band_preview_entry_count": 1200,
        "source_sha256": hashes,
    }
    for tag in tags:
        raw = payload(parsed[tag.file], tag)
        if tag.name == "PWAV":
            values = np.frombuffer(raw[:tag.entry_count], dtype=np.uint8)
            result["blue_preview"] = [[int(value & 0x1F), int(value >> 5)] for value in values]
        elif tag.name == "PWV3":
            values = np.frombuffer(raw[:tag.entry_count], dtype=np.uint8)
            result["blue_detail"] = [[int(value & 0x1F), int(value >> 5)] for value in values]
        elif tag.name == "PWV4":
            values = np.frombuffer(raw[:tag.entry_count * 6], dtype=np.uint8).reshape(-1, 6)
            result["rgb_preview"] = values.astype(int).tolist()
        elif tag.name == "PWV5":
            words = np.frombuffer(raw[:tag.entry_count * 2], dtype=">u2").astype(np.uint16)
            result["rgb_detail"] = [
                [int((word >> 13) & 7), int((word >> 10) & 7), int((word >> 7) & 7), int((word >> 2) & 31)]
                for word in words
            ]
        elif tag.name == "PWV6":
            values = np.frombuffer(raw[:tag.entry_count * 3], dtype=np.uint8).reshape(-1, 3)
            result["three_band_preview"] = values.astype(int).tolist()  # MID, HIGH, LOW
        elif tag.name == "PWV7":
            values = np.frombuffer(raw[:tag.entry_count * 3], dtype=np.uint8).reshape(-1, 3)
            result["three_band_detail"] = values.astype(int).tolist()  # MID, HIGH, LOW
    missing = {"blue_preview", "blue_detail", "rgb_preview", "rgb_detail", "three_band_preview", "three_band_detail"} - result.keys()
    if missing:
        raise ValueError(f"Missing rekordbox detail waveforms: {sorted(missing)}")
    counts = {len(result[name]) for name in ("blue_detail", "rgb_detail", "three_band_detail")}
    if counts != {result["detail_entry_count"]}:
        raise ValueError(f"Unexpected detail entry counts: {counts}")
    preview_counts = {
        "blue_preview": result["blue_preview_entry_count"],
        "rgb_preview": result["rgb_preview_entry_count"],
        "three_band_preview": result["three_band_preview_entry_count"],
    }
    for name, expected in preview_counts.items():
        if len(result[name]) != expected:
            raise ValueError(f"Unexpected {name} entry count: {len(result[name])}")
    return result


def save_ui_overviews(reference, output_dir, width=1200, height=48):
    """Render the compact UI overviews with the same Beat Link-derived rules as the frontend."""
    background = np.array([0x10, 0x12, 0x15, 0xFF], dtype=np.uint8)
    baseline = height - 1

    def js_round(values):
        return np.floor(np.asarray(values) + .5).astype(int)

    def ranges(count):
        for x in range(width):
            start = int(np.floor(x / width * count))
            end = max(start + 1, int(np.ceil((x + 1) / width * count)))
            yield x, start, min(end, count)

    blue = np.asarray(reference["blue_preview"], dtype=np.int32)
    blue_max = max(int(np.max(blue[:, 0])), 1)
    blue_natural = np.zeros((blue_max, len(blue), 4), dtype=np.uint8)
    for segment, (segment_height, whiteness) in enumerate(blue):
        color = [116, 246, 244, 255] if whiteness >= 5 else [43, 89, 255, 255]
        blue_natural[blue_max - segment_height:blue_max, segment] = color
    blue_image = scale_and_composite(blue_natural, width, baseline, background, height)

    rgb = np.asarray(reference["rgb_preview"], dtype=np.int32)
    rgb_image = np.tile(background, (height, width, 1))
    rgb_heights = np.max(rgb[:, 3:6], axis=1)
    rgb_max = max(int(np.max(rgb_heights)), 1)
    for x, start, end in ranges(len(rgb)):
        subset = rgb[start:end]
        selected = subset[np.argmax(np.max(subset[:, 3:6], axis=1))]
        back_height = int(np.max(selected[3:6]))
        front_height = int(selected[5])
        if back_height:
            back_color = np.clip(np.floor(selected[3:6] * 191 / back_height), 0, 255).astype(np.uint8)
            front_color = np.clip(np.floor(selected[3:6] * 255 / back_height), 0, 255).astype(np.uint8)
            back_pixels = round(back_height / rgb_max * baseline)
            front_pixels = round(front_height / rgb_max * baseline)
            rgb_image[baseline - back_pixels:baseline, x, :3] = back_color
            rgb_image[baseline - front_pixels:baseline, x, :3] = front_color

    three = np.asarray(reference["three_band_preview"], dtype=np.int32)
    low_heights = js_round(three[:, 2] * .49)
    mid_heights = js_round(three[:, 2] * .49 + three[:, 0] * .32)
    high_heights = js_round(three[:, 2] * .49 + three[:, 0] * .32 + three[:, 1] * .25)
    three_max = max(int(np.max(high_heights)), 1)
    three_natural = np.zeros((three_max, len(three), 4), dtype=np.uint8)
    for segment in range(len(three)):
        for value, color in (
            (high_heights[segment], [255, 255, 255, 255]),
            (mid_heights[segment], [242, 170, 60, 255]),
            (low_heights[segment], [32, 83, 217, 255]),
        ):
            three_natural[three_max - value:three_max, segment] = color
    three_image = scale_and_composite(three_natural, width, baseline, background, height)

    for filename, image in (
        ("blue_overview_ui.png", blue_image),
        ("rgb_overview_ui.png", rgb_image),
        ("three_band_overview_ui.png", three_image),
    ):
        plt.imsave(output_dir / filename, image)
    (output_dir / "overview_ui_render.json").write_text(json.dumps({
        "width_px": width,
        "height_px": height,
        "dpr": 1,
        "source_columns": {"blue": 400, "rgb": 1200, "three_band": 1200},
        "resampling": "BLUE/3BAND: native Beat Link raster followed by nearest-neighbor image scaling; RGB unchanged",
    }, indent=2), encoding="utf-8")


def scale_and_composite(source, width, rendered_height, background, canvas_height):
    """Nearest-neighbor equivalent of scaling Beat Link's natural preview image."""
    source_y = np.minimum(source.shape[0] - 1, np.floor(np.arange(rendered_height) * source.shape[0] / rendered_height).astype(int))
    source_x = np.minimum(source.shape[1] - 1, np.floor(np.arange(width) * source.shape[1] / width).astype(int))
    scaled = source[source_y[:, None], source_x[None, :]]
    result = np.tile(background, (canvas_height, width, 1))
    alpha = scaled[:, :, 3:4].astype(np.float32) / 255
    result[:rendered_height, :, :3] = np.round(
        scaled[:, :, :3] * alpha + result[:rendered_height, :, :3] * (1 - alpha)
    ).astype(np.uint8)
    return result


def print_preview_numeric_audit(reference, output_dir, rendered_height=47):
    """Print and persist ten unchanged PWAV/PWV6 samples with Beat Link-derived geometry."""
    blue = np.asarray(reference["blue_preview"], dtype=np.int32)
    three = np.asarray(reference["three_band_preview"], dtype=np.int32)
    blue_max = max(int(np.max(blue[:, 0])), 1)
    low_heights = np.floor(three[:, 2] * .49 + .5).astype(int)
    mid_heights = np.floor(three[:, 2] * .49 + three[:, 0] * .32 + .5).astype(int)
    high_heights = np.floor(three[:, 2] * .49 + three[:, 0] * .32 + three[:, 1] * .25 + .5).astype(int)
    three_max = max(int(np.max(np.column_stack((low_heights, mid_heights, high_heights)))), 1)
    blue_rows = []
    three_rows = []
    for position in np.linspace(0, 1, 10):
        blue_index = min(len(blue) - 1, int(round(position * (len(blue) - 1))))
        height_value, whiteness = (int(value) for value in blue[blue_index])
        raw_byte = height_value | (whiteness << 5)
        blue_rows.append((blue_index, raw_byte, height_value, whiteness, blue_max,
                          round(height_value / blue_max * rendered_height)))
        three_index = min(len(three) - 1, int(round(position * (len(three) - 1))))
        mid, high, low = (int(value) for value in three[three_index])
        low_height = int(low_heights[three_index])
        mid_height = int(mid_heights[three_index])
        high_height = int(high_heights[three_index])
        three_rows.append((three_index, mid, high, low, mid_height, high_height, low_height,
                           rendered_height - round(mid_height / three_max * rendered_height),
                           rendered_height - round(high_height / three_max * rendered_height),
                           rendered_height - round(low_height / three_max * rendered_height)))

    print("\nBLUE numeric audit (PWAV)")
    print("index raw height whiteness maxHeight pixelHeight")
    for row in blue_rows:
        print("%5d %3d %6d %9d %9d %11d" % row)
    print("\n3BAND numeric audit (PWV6; y values use bottom baseline)")
    print("index rawMID rawHIGH rawLOW heightMID heightHIGH heightLOW yMID yHIGH yLOW")
    for row in three_rows:
        print("%5d %6d %7d %6d %9d %10d %9d %4d %5d %4d" % row)
    write_csv(output_dir / "blue_numeric_audit.csv",
              ["index", "raw_byte", "decoded_height", "whiteness", "max_height", "pixel_height"], blue_rows)
    write_csv(output_dir / "three_band_numeric_audit.csv",
              ["index", "raw_mid", "raw_high", "raw_low", "height_mid", "height_high", "height_low",
               "pixel_y_mid", "pixel_y_high", "pixel_y_low"], three_rows)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--reference-dir", type=Path, default=Path("reference/rekordbox"))
    parser.add_argument("--output-dir", type=Path, default=Path("output/rekordbox_reference"))
    parser.add_argument("--duration", type=float, default=400.0)
    args = parser.parse_args()
    args.output_dir.mkdir(parents=True, exist_ok=True)

    all_tags = []
    parsed = {}
    hashes = {}
    for filename in ("ANLZ0000.DAT", "ANLZ0000.EXT", "ANLZ0000.2EX"):
        path = args.reference_dir / filename
        data, tags = parse_file(path)
        parsed[filename] = data
        all_tags.extend(tags)
        hashes[filename] = hashlib.sha256(data).hexdigest()

    for tag in all_tags:
        if tag.name in WAVEFORM_TAGS:
            inspect_waveform(parsed[tag.file], tag, args.output_dir, args.duration)

    summary = {
        "reference_directory": str(args.reference_dir),
        "duration_seconds": args.duration,
        "sha256": hashes,
        "tags": [
            {
                **asdict(tag),
                "offset_hex": f"0x{tag.offset:08X}",
                "estimated_entries_per_second": tag.entry_count / args.duration if tag.entry_count else None,
                "documented_interpretation": TAG_INTERPRETATIONS.get(tag.name),
            }
            for tag in all_tags
        ],
    }
    (args.output_dir / "summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    frontend_reference = build_frontend_reference(parsed, all_tags, args.duration, hashes)
    (args.output_dir / "rekordbox_waveforms.json").write_text(
        json.dumps(frontend_reference, separators=(",", ":")), encoding="utf-8"
    )
    save_ui_overviews(frontend_reference, args.output_dir)
    print_preview_numeric_audit(frontend_reference, args.output_dir)
    write_csv(args.output_dir / "tags.csv",
              ["file", "tag", "offset", "offset_hex", "header_size", "size", "entry_bytes", "entry_count", "entries_per_second"],
              ((tag.file, tag.name, tag.offset, f"0x{tag.offset:08X}", tag.header_size, tag.size,
                tag.entry_bytes, tag.entry_count, tag.entry_count / args.duration if tag.entry_count else "")
               for tag in all_tags))

    for filename in parsed:
        print(filename)
        for tag in (item for item in all_tags if item.file == filename):
            rate = f", {tag.entry_count / args.duration:.3f}/s" if tag.entry_count else ""
            entries = f", entries={tag.entry_count}, bytes/entry={tag.entry_bytes}{rate}" if tag.entry_count else ""
            print(f"  {tag.name} @ 0x{tag.offset:08X}, size={tag.size}, header={tag.header_size}{entries}")
    print(f"Wrote diagnostics to {args.output_dir}")


if __name__ == "__main__":
    main()
