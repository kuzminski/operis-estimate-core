import json
import sys

from estimate.parsers import ParseError, parse_file


def restrict_resources():
    try:
        import resource

        memory_limit = 512 * 1024 * 1024
        resource.setrlimit(resource.RLIMIT_AS, (memory_limit, memory_limit))
        resource.setrlimit(resource.RLIMIT_CPU, (45, 50))
        resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))
    except (ImportError, OSError, ValueError):
        pass


def main(argv):
    if len(argv) != 5:
        return 2
    input_path, original_name, upload_hash, output_path = argv[1:]
    restrict_resources()
    try:
        result = parse_file(input_path, original_name, upload_hash)
    except ParseError as exc:
        result = {"error": str(exc)}
    with open(output_path, "w", encoding="utf-8", newline="\n") as output:
        json.dump(result, output, ensure_ascii=False, separators=(",", ":"))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
