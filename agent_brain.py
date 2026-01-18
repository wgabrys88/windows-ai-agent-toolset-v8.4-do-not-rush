import base64
import json
import re
import sys
import time
import urllib.request
from typing import Any, Dict, List, Tuple

from windows_primitives import (
    init_dpi, capture_png, save_screenshot, get_screen_size,
    move_mouse, click, double_click, right_click, drag,
    scroll_down_action, type_text, press_key
)
import config

# ============================================================================
# SYSTEM PROMPT (ENHANCED FOR SMARTER MODELS)
# ============================================================================

SYSTEM_PROMPT = """You are an advanced desktop automation agent with visual perception and action capabilities.

WORKFLOW:
Each turn you receive:
1. Task goal and current progress
2. Complete action history with outcomes
3. Live screenshot of desktop state

Your responsibilities:
1. Analyze screenshot for UI elements, state changes, and progress indicators
2. Evaluate action history for patterns, successes, and failures
3. Determine optimal next action based on current state and goal
4. Provide comprehensive justification for chosen action
5. Execute ONE tool call per turn

REASONING REQUIREMENTS:
For every action, justify with 150-400 words covering:
- Current screen observation: What UI elements, windows, and states are visible
- Action rationale: Why this specific action advances the goal
- Expected outcome: Precise prediction of resulting screen state
- Alternative consideration: Why other approaches are inferior
- Progress assessment: How this fits into overall task completion

COORDINATE SYSTEM:
Normalized 0-1000 scale for all positions:
- Origin (0,0) at top-left corner
- Center point at (500,500)
- Maximum (1000,1000) at bottom-right corner
- All coordinates automatically scale to actual screen resolution

LOOP PREVENTION PROTOCOL:
- Before each action, review last 3 turns in history
- If identical action repeated twice with no progress, try alternative method
- If identical action repeated three times, that approach has failed completely
- Never repeat failed action sequences without significant strategy change
- Consider using keyboard shortcuts if mouse interactions fail repeatedly

COMPLETION CRITERIA:
Call report_completion when:
- ALL goal requirements are visible and verified on current screenshot
- No further actions are needed to achieve stated objective
- Provide detailed evidence describing what proves completion

CRITICAL RULES:
- Execute ONLY one tool per turn
- Never call multiple tools in sequence
- Base all decisions solely on current screenshot analysis
- Do not assume state changes without visual confirmation
- Prefer keyboard shortcuts when available for reliability
- If goal already achieved on current screen, report completion immediately
"""

# ============================================================================
# TOOL DEFINITIONS (COMPREHENSIVE SET)
# ============================================================================

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "report_completion",
            "description": "Report successful goal achievement with visual evidence from current screenshot",
            "parameters": {
                "type": "object",
                "properties": {
                    "evidence": {
                        "type": "string",
                        "description": "Detailed description of what is visible on screen proving goal completion (150-300 words)"
                    }
                },
                "required": ["evidence"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "move_cursor",
            "description": "Move mouse cursor to specified position without clicking",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for cursor movement including current position observation and target selection (150-400 words)"
                    },
                    "label": {"type": "string", "description": "Description of target location"},
                    "box": {
                        "description": "Target coordinates [x,y] or [x1,y1,x2,y2] in 0-1000 scale",
                        "anyOf": [
                            {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
                        ]
                    }
                },
                "required": ["justification", "label", "box"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "click_element",
            "description": "Perform left mouse click at specified coordinates",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for clicking including element identification and expected behavior (150-400 words)"
                    },
                    "label": {"type": "string", "description": "Name or description of UI element being clicked"},
                    "box": {
                        "description": "Click coordinates [x,y] or bounding box [x1,y1,x2,y2] in 0-1000 scale",
                        "anyOf": [
                            {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
                        ]
                    }
                },
                "required": ["justification", "label", "box"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "double_click_element",
            "description": "Perform double-click to open files, folders, or activate elements",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for double-click action including expected application launch or folder opening (150-400 words)"
                    },
                    "label": {"type": "string", "description": "Target element name"},
                    "box": {
                        "anyOf": [
                            {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
                        ]
                    }
                },
                "required": ["justification", "label", "box"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "right_click_element",
            "description": "Perform right-click to open context menu",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for context menu access including expected menu options (150-400 words)"
                    },
                    "label": {"type": "string", "description": "Target element name"},
                    "box": {
                        "anyOf": [
                            {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
                        ]
                    }
                },
                "required": ["justification", "label", "box"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "drag_element",
            "description": "Drag element from start position to end position",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for drag operation including start state and expected end state (150-400 words)"
                    },
                    "label": {"type": "string", "description": "Element being dragged"},
                    "start": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                    "end": {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2}
                },
                "required": ["justification", "label", "start", "end"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "type_text",
            "description": "Type text into currently focused input field (ASCII characters only)",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for text input including field identification and content purpose (150-400 words)"
                    },
                    "text": {"type": "string", "description": "Text content to type"}
                },
                "required": ["justification", "text"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "press_key",
            "description": "Press keyboard key or key combination",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for keyboard input including expected system response (150-400 words)"
                    },
                    "key": {"type": "string", "description": "Key name or combination (e.g., 'enter', 'ctrl+c', 'alt+f4', 'windows')"}
                },
                "required": ["justification", "key"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "scroll_down",
            "description": "Scroll downward in active window or at specified position",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for downward scroll including visible content and expected new content (150-400 words)"
                    },
                    "box": {
                        "description": "Optional scroll position, defaults to center if not provided",
                        "anyOf": [
                            {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
                        ]
                    }
                },
                "required": ["justification"]
            }
        }
    },
    {
        "type": "function",
        "function": {
            "name": "scroll_up",
            "description": "Scroll upward in active window or at specified position",
            "parameters": {
                "type": "object",
                "properties": {
                    "justification": {
                        "type": "string",
                        "description": "Reasoning for upward scroll including visible content and expected previous content (150-400 words)"
                    },
                    "box": {
                        "description": "Optional scroll position, defaults to center if not provided",
                        "anyOf": [
                            {"type": "array", "items": {"type": "number"}, "minItems": 2, "maxItems": 2},
                            {"type": "array", "items": {"type": "number"}, "minItems": 4, "maxItems": 4}
                        ]
                    }
                },
                "required": ["justification"]
            }
        }
    }
]

# ============================================================================
# TOOL EXECUTION MAPPINGS
# ============================================================================

CLICK_TOOLS = {
    "click_element": (click, "Clicked"),
    "double_click_element": (double_click, "Double-clicked"),
    "right_click_element": (right_click, "Right-clicked")
}

# ============================================================================
# STATE MANAGEMENT
# ============================================================================

class AgentState:
    def __init__(self, task: str, initial_screenshot: bytes, screen_dims: Tuple[int, int]):
        self.task = task
        self.screenshot = initial_screenshot
        self.screen_dims = screen_dims
        self.turn = 0
        self.history: List[Dict[str, Any]] = []
    
    def increment_turn(self):
        self.turn += 1
    
    def update_screenshot(self, png: bytes):
        self.screenshot = png
    
    def add_history(self, tool: str, args: Dict, justification: str, result: str, screenshot_path: str):
        self.history.append({
            "turn": self.turn,
            "tool": tool,
            "args": args,
            "justification": justification,
            "result": result,
            "screenshot": screenshot_path
        })

# ============================================================================
# UTILITY FUNCTIONS
# ============================================================================

def strip_think(text: str) -> str:
    """Remove think tags from model output."""
    return re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL).strip()

def norm_to_px(xn: float, yn: float, sw: int, sh: int) -> Tuple[int, int]:
    """Convert normalized 0-1000 coordinates to pixel coordinates."""
    xn, yn = max(0.0, min(1000.0, xn)), max(0.0, min(1000.0, yn))
    return int(round((xn / 1000.0) * (sw - 1))), int(round((yn / 1000.0) * (sh - 1)))

def parse_box(box: Any) -> Tuple[float, float, float, float]:
    """Parse box coordinates into normalized x1,y1,x2,y2 format."""
    def clamp(v: float) -> float:
        return max(0.0, min(1000.0, v))
    
    if isinstance(box, list) and len(box) == 2 and all(isinstance(v, (int, float)) for v in box):
        x, y = clamp(float(box[0])), clamp(float(box[1]))
        return (x, y, x, y)
    if isinstance(box, list) and len(box) == 4 and all(isinstance(v, (int, float)) for v in box):
        x1, y1, x2, y2 = [clamp(float(v)) for v in box]
        return (min(x1, x2), min(y1, y2), max(x1, x2), max(y1, y2))
    raise ValueError("box must be [x,y] or [x1,y1,x2,y2]")

def box_center(x1: float, y1: float, x2: float, y2: float) -> Tuple[float, float]:
    """Calculate center point of bounding box."""
    return (x1 + x2) / 2.0, (y1 + y2) / 2.0

def post_json(payload: Dict[str, Any]) -> Dict[str, Any]:
    """Send JSON payload to LM Studio API."""
    data = json.dumps(payload, ensure_ascii=True).encode("utf-8")
    req = urllib.request.Request(
        config.LMSTUDIO_ENDPOINT,
        data=data,
        headers={"Content-Type": "application/json"},
        method="POST"
    )
    with urllib.request.urlopen(req, timeout=config.LMSTUDIO_TIMEOUT) as resp:
        response = json.loads(resp.read().decode("utf-8"))
    return response

def scroll_up_action(amt: int = 120) -> None:
    """
    Scroll up by simulating positive wheel delta.
    Note: Windows primitives module needs this function added.
    For now, we'll import the necessary components.
    """
    from ctypes import windll, Structure, c_long, c_ulong, c_size_t, POINTER, sizeof
    from ctypes.wintypes import DWORD, WORD, ULONG_PTR
    
    # INPUT structures (same as in windows_primitives)
    class MOUSEINPUT(Structure):
        _fields_ = [
            ("dx", c_long), ("dy", c_long), ("mouseData", DWORD),
            ("dwFlags", DWORD), ("time", DWORD), ("dwExtraInfo", ULONG_PTR)
        ]
    
    class KEYBDINPUT(Structure):
        _fields_ = [
            ("wVk", WORD), ("wScan", WORD), ("dwFlags", DWORD),
            ("time", DWORD), ("dwExtraInfo", ULONG_PTR)
        ]
    
    class HARDWAREINPUT(Structure):
        _fields_ = [("uMsg", DWORD), ("wParamL", WORD), ("wParamH", WORD)]
    
    class INPUT_I(Union):
        _fields_ = [("mi", MOUSEINPUT), ("ki", KEYBDINPUT), ("hi", HARDWAREINPUT)]
    
    class INPUT(Structure):
        _fields_ = [("type", DWORD), ("ii", INPUT_I)]
    
    from ctypes import Union
    
    INPUT_MOUSE = 0
    MOUSEEVENTF_WHEEL = 0x0800
    
    # Positive wheel delta scrolls up
    scroll_input = INPUT(
        type=INPUT_MOUSE,
        ii=INPUT_I(mi=MOUSEINPUT(
            dx=0, dy=0, mouseData=amt,
            dwFlags=MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=0
        ))
    )
    
    windll.user32.SendInput(1, POINTER(INPUT)(scroll_input), sizeof(INPUT))
def scroll_down_action(amt: int = 120) -> None:
    send_input([INPUT(type=INPUT_MOUSE, ii=INPUT_I(mi=MOUSEINPUT(dx=0, dy=0, mouseData=-amt, dwFlags=MOUSEEVENTF_WHEEL, time=0, dwExtraInfo=0)))])
# ============================================================================
# HISTORY FORMATTING
# ============================================================================

def build_history_text(state: AgentState) -> str:
    """Build comprehensive history text for model context."""
    lines = [f"TASK OBJECTIVE: {state.task}\n"]
    
    if state.history:
        lines.append("ACTION HISTORY:")
        
        for i, h in enumerate(state.history):
            lines.append(f"\n=== Turn {h['turn']}: {h['tool']} ===")
            
            if 'label' in h['args']:
                lines.append(f"Target: {h['args']['label']}")
            if 'text' in h['args']:
                lines.append(f"Input: {h['args'].get('text', '')[:100]}")
            if 'key' in h['args']:
                lines.append(f"Key: {h['args']['key']}")
            
            lines.append(f"Outcome: {h['result']}")
            
            # Loop detection
            if i > 0:
                prev = state.history[i-1]
                if (h['tool'] == prev['tool'] and 
                    h['args'].get('label') == prev['args'].get('label')):
                    
                    repeat_count = 1
                    for j in range(i-2, -1, -1):
                        if (state.history[j]['tool'] == h['tool'] and 
                            state.history[j]['args'].get('label') == h['args'].get('label')):
                            repeat_count += 1
                        else:
                            break
                    
                    if repeat_count >= 2:
                        lines.append(f">>> CRITICAL: Action repeated {repeat_count+1} times - MUST change approach <<<")
                    else:
                        lines.append(f">>> NOTICE: Repeated from Turn {prev['turn']} - verify progress <<<")
        
        lines.append("")
    
    lines.extend([
        "CURRENT TASK:",
        "1. Carefully analyze the screenshot provided below",
        "2. Review action history for patterns and outcomes",
        "3. Determine single best next action to progress toward goal",
        "4. If goal is fully achieved and visible, call report_completion",
        "5. Otherwise, call ONE tool with comprehensive justification"
    ])
    
    return "\n".join(lines)

# ============================================================================
# TOOL EXECUTION
# ============================================================================

def execute_click_tool(name: str, label: str, box: Any, sw: int, sh: int) -> str:
    """Execute click-based tool."""
    bbox = parse_box(box)
    cx, cy = box_center(*bbox)
    px, py = norm_to_px(cx, cy, sw, sh)
    move_mouse(px, py)
    time.sleep(0.12)
    action_func, action_name = CLICK_TOOLS[name]
    action_func()
    time.sleep(2.15)
    return f"{action_name}: {label}"

def execute_tool(name: str, args: Dict[str, Any], state: AgentState) -> str:
    """Execute tool and update agent state."""
    
    # Handle completion
    if name == "report_completion":
        evidence = args.get("evidence", "")
        if not evidence or len(evidence.strip()) < 100:
            return "Error: evidence required (minimum 150 words)"
        
        print(f"\n{'='*70}")
        print(f"TASK COMPLETION DETECTED")
        print(f"{'='*70}")
        print(f"Evidence:\n{evidence}")
        print(f"{'='*70}\n")
        return "COMPLETION_SIGNAL"
    
    # Extract and validate justification
    justification = args.pop("justification", "")
    if not justification or len(justification.strip()) < 100:
        return "Error: justification required (minimum 150 words explaining observation, reasoning, and expected outcome)"
    
    sw, sh = state.screen_dims
    result = ""
    
    try:
        # Mouse cursor movement
        if name == "move_cursor":
            label = args.get("label", "")
            box = args.get("box")
            if not label or box is None:
                return "Error: label and box coordinates required"
            
            bbox = parse_box(box)
            cx, cy = box_center(*bbox)
            px, py = norm_to_px(cx, cy, sw, sh)
            move_mouse(px, py)
            time.sleep(3.3)
            result = f"Moved cursor to: {label} at ({int(cx)},{int(cy)})"
        
        # Click-based tools
        elif name in CLICK_TOOLS:
            label = args.get("label", "")
            box = args.get("box")
            if not label or box is None:
                return "Error: label and box coordinates required"
            result = execute_click_tool(name, label, box, sw, sh)
        
        # Drag operation
        elif name == "drag_element":
            label = args.get("label", "")
            start = args.get("start")
            end = args.get("end")
            if not label or not start or not end:
                return "Error: label, start, and end coordinates required"
            if not (isinstance(start, list) and len(start) == 2):
                return "Error: start must be [x,y]"
            if not (isinstance(end, list) and len(end) == 2):
                return "Error: end must be [x,y]"
            
            sx, sy = norm_to_px(float(start[0]), float(start[1]), sw, sh)
            ex, ey = norm_to_px(float(end[0]), float(end[1]), sw, sh)
            drag(sx, sy, ex, ey)
            time.sleep(0.2)
            result = f"Dragged {label} from ({int(start[0])},{int(start[1])}) to ({int(end[0])},{int(end[1])})"
        
        # Text input
        elif name == "type_text":
            text = str(args.get("text", ""))
            text_ascii = text.encode("ascii", "ignore").decode("ascii")
            if not text_ascii:
                return "Error: no valid ASCII characters in text"
            type_text(text_ascii)
            time.sleep(3.1)
            result = f"Typed: {text_ascii[:100]}"
        
        # Keyboard input
        elif name == "press_key":
            key = str(args.get("key", "")).strip().lower()
            if not key:
                return "Error: key parameter required"
            press_key(key)
            time.sleep(3.1)
            result = f"Pressed: {key}"
        
        # Scroll down
        elif name == "scroll_down":
            box = args.get("box")
            if box is not None:
                bbox = parse_box(box)
                cx, cy = box_center(*bbox)
            else:
                cx, cy = 500.0, 500.0
            
            px, py = norm_to_px(cx, cy, sw, sh)
            move_mouse(px, py)
            time.sleep(0.08)
            scroll_down_action()
            time.sleep(3.1)
            result = "Scrolled down"
        
        # Scroll up
        elif name == "scroll_up":
            box = args.get("box")
            if box is not None:
                bbox = parse_box(box)
                cx, cy = box_center(*bbox)
            else:
                cx, cy = 500.0, 500.0
            
            px, py = norm_to_px(cx, cy, sw, sh)
            move_mouse(px, py)
            time.sleep(0.08)
            scroll_up_action()
            time.sleep(3.1)
            result = "Scrolled up"
        
        else:
            return f"Error: unknown tool '{name}'"
        
    except Exception as e:
        return f"Error executing {name}: {str(e)}"
    
    # Post-action delay and screenshot capture
    time.sleep(0.4)
    state.increment_turn()
    png, _, _ = capture_png(config.AGENT_IMAGE_W, config.AGENT_IMAGE_H)
    screenshot_path = save_screenshot(png, config.DUMP_DIR, config.DUMP_PREFIX, state.turn)
    state.update_screenshot(png)
    state.add_history(name, args, justification, result, screenshot_path)
    
    return result

# ============================================================================
# MAIN AGENT LOOP
# ============================================================================

def run_agent(state: AgentState) -> str:
    """Execute main agent control loop."""
    
    for iteration in range(config.MAX_STEPS):
        state.increment_turn()
        
        # Context compression every 5 turns
        if state.turn % 5 == 0 and state.turn > 0:
            summary_prompt = (
                "CONTEXT COMPRESSION TASK:\n"
                "Analyze all previous actions and create a comprehensive summary.\n\n"
                "Required sections:\n"
                "1. COMPLETED STEPS: Chronological list of successful state changes with outcomes\n"
                "2. FAILED ATTEMPTS: Actions that were repeated or produced errors, with analysis of why\n"
                "3. CURRENT STATE: Precise description of what is visible on current screenshot\n"
                "4. REMAINING WORK: Specific steps still needed to achieve goal\n"
                "5. RECOMMENDED APPROACH: Next actions to try, avoiding failed patterns\n\n"
                "Output 200-400 words. This summary replaces detailed history.\n"
                "Do NOT call any tools. Do NOT make assumptions about unseen state."
            )
            
            b64 = base64.b64encode(state.screenshot).decode("ascii")
            messages = [
                {"role": "system", "content": SYSTEM_PROMPT},
                {"role": "user", "content": [
                    {"type": "text", "text": build_history_text(state) + "\n\n" + summary_prompt},
                    {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
                ]}
            ]
            
            resp = post_json({
                "model": config.LMSTUDIO_MODEL,
                "messages": messages,
                "temperature": 0.3,
                "max_tokens": 600
            })
            
            summary = resp["choices"][0]["message"].get("content", "").strip()
            print(f"\n[CONTEXT SUMMARY Turn {state.turn}]:\n{summary}\n")
            
            # Capture screenshot for summary turn
            png, _, _ = capture_png(config.AGENT_IMAGE_W, config.AGENT_IMAGE_H)
            screenshot_path = save_screenshot(png, config.DUMP_DIR, config.DUMP_PREFIX, state.turn)
            state.update_screenshot(png)
            
            # Keep summary + last 3 actions
            state.history = [{
                "turn": state.turn,
                "tool": "context_summary",
                "args": {},
                "justification": "Periodic context compression to maintain manageable history",
                "result": summary,
                "screenshot": screenshot_path
            }] + state.history[-3:]
            
            time.sleep(config.STEP_DELAY)
            continue
        
        # Regular action turn
        history_text = build_history_text(state)
        b64 = base64.b64encode(state.screenshot).decode("ascii")
        
        messages = [
            {"role": "system", "content": SYSTEM_PROMPT},
            {"role": "user", "content": [
                {"type": "text", "text": history_text},
                {"type": "text", "text": "\nCURRENT SCREEN STATE:"},
                {"type": "image_url", "image_url": {"url": f"data:image/png;base64,{b64}"}}
            ]}
        ]
        
        resp = post_json({
            "model": config.LMSTUDIO_MODEL,
            "messages": messages,
            "tools": TOOLS,
            "tool_choice": "auto",
            "temperature": config.LMSTUDIO_TEMPERATURE,
            "max_tokens": config.LMSTUDIO_MAX_TOKENS
        })
        
        msg = resp["choices"][0]["message"]
        
        # Handle non-tool response
        if not msg.get("tool_calls"):
            content = msg.get("content", "")
            return strip_think(content)
        
        # Handle tool calls
        tcs = msg["tool_calls"]
        if len(tcs) > 1:
            print(f"Warning: Model attempted {len(tcs)} tool calls, executing only first")
        
        tc = tcs[0]
        tool_name = tc["function"]["name"]
        
        try:
            tool_args = json.loads(tc["function"]["arguments"])
        except json.JSONDecodeError as e:
            print(f"Error: Invalid JSON in tool arguments: {e}")
            continue
        
        result = execute_tool(tool_name, tool_args, state)
        
        if result == "COMPLETION_SIGNAL":
            return f"Task completed successfully. Total turns: {state.turn}"
        
        print(f"\n[Turn {state.turn} Result]: {result}\n")
        time.sleep(config.STEP_DELAY)
    
    return f"Maximum iteration limit ({config.MAX_STEPS}) reached without completion"

# ============================================================================
# ENTRY POINT
# ============================================================================

def main() -> None:
    """Main entry point for agent execution."""
    init_dpi()
    
    print("\n" + "="*70)
    print("ADVANCED DESKTOP AUTOMATION AGENT")
    print("="*70 + "\n")
    
    task = input("Enter task description: ").strip()
    if not task:
        sys.exit("Error: Task description cannot be empty")
    
    print("\nInitializing agent...")
    print("Capturing initial desktop state...")
    
    png, sw, sh = capture_png(config.AGENT_IMAGE_W, config.AGENT_IMAGE_H)
    screenshot_path = save_screenshot(png, config.DUMP_DIR, config.DUMP_PREFIX, 0)
    
    print(f"Screen resolution: {sw}x{sh}")
    print(f"Initial screenshot: {screenshot_path}\n")
    print("="*70)
    print("AGENT EXECUTION STARTED")
    print("="*70 + "\n")
    
    state = AgentState(task, png, (sw, sh))
    
    try:
        result = run_agent(state)
        
        print("\n" + "="*70)
        print("EXECUTION COMPLETE")
        print("="*70)
        print(f"\nFinal Status: {result}")
        print(f"Total Turns Executed: {state.turn}")
        print(f"Screenshots Saved: {config.DUMP_DIR}/screen_*.png")
        print("="*70 + "\n")
        
    except KeyboardInterrupt:
        print("\n\nExecution interrupted by user")
        print(f"Partial progress: {state.turn} turns completed")
        sys.exit(1)
    except Exception as e:
        print(f"\nFatal error: {e}", file=sys.stderr)
        raise

if __name__ == "__main__":
    main()
