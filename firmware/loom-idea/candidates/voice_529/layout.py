"""Read-only comparison of a known Vibe partition table and stock 0.5.0."""
import argparse
from hashlib import sha256
from pathlib import Path

from esptool.bin_image import LoadFirmwareImage
from measure import original

TABLE_SHA = "4374c13acac9472e1a6a9c5ff2ab2bf9ed4a48c4791e68f788a757b90eb6ef27"
STOCK_SHA = "bd45c135034d50cd9d0d36cfbe5219c2e760274d27d87a0087ec4bc38206b10e"
GEN = (original.ROOT / "firmware/.build-cache/builds/2026-10-27-native-control-01"
       / "esp-idf/components/partition_table/gen_esp32part.py")
ONBOARD = (original.PROJECT / ".deps/display-build-496-stable-display"
           / "build/partition_table/partition-table.bin")


def inspect(stock_path):
    gen = original.load("esp_partition_parser", GEN)
    current = ONBOARD.read_bytes().ljust(4096, b"\xff")
    stock = original.pin(stock_path, STOCK_SHA)
    older = gen.PartitionTable.from_binary(current[:0xC00])
    table = stock[0x8000:0x9000]
    newer = gen.PartitionTable.from_binary(table[:0xC00])
    original.need(sha256(current).hexdigest() == TABLE_SHA, "Archived Vibe table changed")
    for name, entries in (("Vibe 0.4.1 archived layout", older), ("Factory 0.5.0 local image", newer)):
        print(name)
        print(entries.to_csv(simple_formatting=False), end="")
    first = next(p for p in older if p.name == "main_app")
    main = next(p for p in newer if p.name == "main_app")
    original.need(first.offset == main.offset == 0x210000
                  and (first.size, main.size) == (1984 * 1024, 8000 * 1024), "Unexpected layout")
    vibe = next(p for p in newer if p.name == "vibe_mode")
    for partition in (main, vibe):
        data = stock[partition.offset:partition.offset + partition.size]
        image = LoadFirmwareImage("esp32s31", data)
        original.need(image.calculate_checksum() == image.checksum
                      and image.append_digest and image.stored_digest == image.calc_digest,
                      f"Invalid stock {partition.name} image")
        length = image.data_length + 32
        original.need(length <= partition.size, f"Stock {partition.name} image exceeds its partition")
        print(f"{partition.name}: checked {length} bytes, capacity {partition.size}, "
              f"headroom {partition.size - length}")
    print("Vibe 0.4.1 partition SHA-256:", TABLE_SHA)
    print("Factory 0.5.0 partition SHA-256:", sha256(table).hexdigest())
    print("PASS distinct layouts; a normal app-only OTA cannot change capacity")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("stock_image", type=Path)
    args = parser.parse_args()
    inspect(args.stock_image.absolute())
