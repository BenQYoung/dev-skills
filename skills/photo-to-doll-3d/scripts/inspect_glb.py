"""检查 GLB 容器与网格复杂度；仅用标准库，不修改模型。"""

import argparse
import json
import struct
from pathlib import Path


def inspect(path):
    """读取 GLB 2 JSON 块并报告原始网格统计，不代替完整 glTF 验证。"""
    data = Path(path).read_bytes()
    if len(data) < 20:
        raise ValueError("文件过短，不是完整 GLB")
    magic, version, length = struct.unpack_from("<4sII", data)
    if magic != b"glTF" or version != 2 or length != len(data):
        raise ValueError("GLB 标识、版本或声明长度不正确")
    offset, chunks = 12, []
    while offset < length:
        if offset + 8 > length:
            raise ValueError("GLB 块头不完整")
        size, kind = struct.unpack_from("<II", data, offset)
        offset += 8
        if size % 4 or offset + size > length:
            raise ValueError("GLB 块未对齐或越界")
        chunks.append((kind, data[offset:offset + size]))
        offset += size
    if not chunks or chunks[0][0] != 0x4E4F534A:
        raise ValueError("缺少首个 JSON 块")
    doc = json.loads(chunks[0][1])
    accessors = doc.get("accessors", [])
    vertices, triangles, modes = 0, 0, set()
    for mesh in doc.get("meshes", []):
        for primitive in mesh.get("primitives", []):
            position = primitive.get("attributes", {}).get("POSITION")
            if position is None:
                raise ValueError("网格缺少 POSITION")
            count = accessors[position]["count"]
            vertices += count
            indices = primitive.get("indices")
            elements = count if indices is None else accessors[indices]["count"]
            mode = primitive.get("mode", 4)
            modes.add(mode)
            if mode == 4:
                triangles += elements // 3
            elif mode in (5, 6):
                triangles += max(0, elements - 2)
    if not vertices:
        raise ValueError("没有可显示网格")
    # 只报告外部资源数量，避免输出可能带签名的地址。
    external = sum(
        bool(item.get("uri")) and not item["uri"].startswith("data:")
        for key in ("buffers", "images") for item in doc.get(key, [])
    )
    return {
        "bytes": length, "meshes": len(doc.get("meshes", [])),
        "primitive_vertices": vertices, "triangles": triangles,
        "primitive_modes": sorted(modes), "materials": len(doc.get("materials", [])),
        "images": len(doc.get("images", [])), "external_resources": external,
        "required_extensions": doc.get("extensionsRequired", []),
        "animations": len(doc.get("animations", [])),
        "note": "按网格 primitive 计数，未累计节点实例；未检查解码、拓扑和外观",
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", type=Path)
    args = parser.parse_args()
    try:
        print(json.dumps(inspect(args.model), ensure_ascii=False, indent=2))
    except (OSError, ValueError, KeyError, IndexError, TypeError) as error:
        parser.exit(1, f"GLB 检查失败：{error}\n")
