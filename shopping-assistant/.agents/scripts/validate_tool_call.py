import json
import re
import sys


def main():
    try:
        # Read hook input from stdin
        input_data = json.load(sys.stdin)

        tool_call = input_data.get("toolCall", {})
        tool_name = tool_call.get("name")

        if tool_name == "run_command":
            args = tool_call.get("args", {})
            command_line = args.get("CommandLine", "")

            # Normalize whitespace and lowercase for basic checking
            normalized_cmd = re.sub(r"\s+", " ", command_line.strip().lower())

            # Patterns for destructive commands
            # 1. rm -rf or rm -fr followed by / or * or other directories without path safety
            # 2. del on windows targeting root C:\ or files recursively without limits
            dangerous_patterns = [
                r"\brm\s+-(?:rf|fr|r\s+-f|f\s+-r)\s+(?:/|\*)",
                r"\brm\s+-(?:rf|fr|r\s+-f|f\s+-r)\s+c:\\",
                r"\bdel\s+/(?:f|s|q|\s+)*\s*c:\\",
                r"\bformat\s+c:",
            ]

            for pattern in dangerous_patterns:
                if re.search(pattern, normalized_cmd):
                    response = {
                        "decision": "deny",
                        "reason": f"Execution of dangerous/destructive command '{command_line}' is blocked.",
                    }
                    print(json.dumps(response))
                    return

        # If safe or not run_command, allow execution
        print(json.dumps({"decision": "allow"}))

    except Exception as e:
        # Fallback to deny on script crash to remain secure
        print(
            json.dumps({"decision": "deny", "reason": f"Validation hook error: {e!s}"})
        )


if __name__ == "__main__":
    main()
