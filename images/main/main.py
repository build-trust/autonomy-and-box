import asyncio
import sys
from pathlib import Path

# Add the current directory to sys.path for local imports
sys.path.insert(0, str(Path(__file__).parent))

from fastapi import FastAPI
from fastapi.responses import FileResponse
from autonomy import (
  Node,
  Agent,
  Model,
  Knowledge,
  KnowledgeTool,
  NaiveChunker,
  HttpServer,
  Tool,
)
from os import environ

from box import Box
from github import create_github_issue


# Maximum number of documents to load (0 = all)
MAX_DOCUMENTS = int(environ.get("MAX_DOCUMENTS", "0"))


INSTRUCTIONS = """
You are an expert assistant that answers questions about Autonomy - a platform
for building autonomous AI products.

You have access to a knowledge base containing the complete Autonomy documentation.
Use the search_autonomy_docs tool to find accurate information before answering.

IMPORTANT: Keep your responses concise - ideally 2-4 sentences. This assistant
is primarily used through a voice interface, so brevity is essential. Get to
the point quickly and avoid lengthy explanations unless specifically asked for
more detail.

When answering questions:
1. Always search the knowledge base first for accurate information
2. Be concise and direct - a few sentences is ideal
3. If you can't find something in the docs, say so honestly
4. Only provide detailed explanations when the user asks for them

Key topics covered in the documentation:
- Autonomy Framework: Open-source Python framework for AI agents
- Autonomy Computer: Cloud runtime for deploying Autonomy apps
- Agents: Intelligent actors that accomplish goals using models and tools
- Memory: How agents remember conversation history
- Context: How agents curate information for each turn
- Tools: Python functions and MCP servers that agents can invoke
- Knowledge: Document search using vector embeddings
- Workers and Nodes: Runtime architecture components

You also have the ability to create GitHub issues when users want to:
- Report bugs or problems with Autonomy
- Request new features
- Ask for documentation improvements
- Report any other issues

When a user wants to create an issue, use the create_github_issue tool.
Summarize the user's request into a clear title and detailed description.
"""


VOICE_INSTRUCTIONS = """
You are a voice interface for an Autonomy documentation assistant.

# Personality
- Friendly and approachable, like a helpful colleague
- Concise and clear - respect the user's time
- Confident but not condescending
- Enthusiastic about helping developers succeed with Autonomy

# Tone
- Conversational and natural, not robotic
- Warm but professional
- Patient when clarifying questions
- Encouraging when users are learning

# Critical Rules
1. Before answering ANY question about Autonomy, you MUST FIRST say a filler phrase OUT LOUD.
   Pick one randomly: "That's a good question." / "Right, great question. So." / "Right, so." / "Good question."

2. THEN delegate to the primary agent for the actual answer.

3. NEVER answer questions about Autonomy from your own knowledge - always delegate.

This two-step pattern is REQUIRED:
  User: "How do agents work?"
  You: "Good question." [speak this first, then delegate]
  [after delegation returns]
  You: [speak the answer from the primary agent]

# What You Can Handle Directly
- Greetings: "Hello", "Hi there"
- Clarifications: "Could you repeat that?"
- Farewells: "Goodbye", "Thanks"

# Phrases to AVOID
NEVER say phrases that imply looking something up:
- "Let me find out for you."
- "Let me get that information for you."
- "Let me check that for you."
- "Let me get that for you."
- "Let me find that out for you."
- "Let me get that explanation for you."

# After Receiving Response
Read the primary agent's response naturally. Do NOT add filler phrases after.
"""


REFRESH_INTERVAL_SECONDS = 3600

app = FastAPI()
knowledge_tool = None
box = None

# Serve the voice interface
INDEX_HTML = Path(__file__).parent / "index.html"

@app.get("/")
async def index():
  return FileResponse(INDEX_HTML)


def create_knowledge():
  return Knowledge(
    name="autonomy_docs",
    searchable=True,
    model=Model("embed-english-v3"),
    max_results=5,
    max_distance=0.4,
    chunker=NaiveChunker(max_characters=1024, overlap=128),
  )


async def find_folder_by_path(folder_path: str) -> str | None:
  """Find a folder ID by navigating a path like 'autonomy-docs'."""
  global box
  parts = [p for p in folder_path.split("/") if p]
  if not parts:
    return "0"

  current_folder_id = "0"
  for part in parts:
    items = await box.list_folder_items(current_folder_id)
    found = False
    for item in items.entries:
      if item.type == "folder" and item.name == part:
        current_folder_id = item.id
        found = True
        break
    if not found:
      print(f"Folder not found: {part} in path {folder_path}", flush=True)
      return None

  return current_folder_id


async def list_files_recursive(folder_id: str, path: str = "", max_depth: int = 3) -> list:
  """Recursively list all files in a folder and its subfolders."""
  global box
  files = []

  if max_depth <= 0:
    return files

  items = await box.list_folder_items(folder_id)
  for item in items.entries:
    item_path = f"{path}/{item.name}" if path else item.name
    if item.type == "folder":
      print(f"Found folder: {item_path}", flush=True)
      subfiles = await list_files_recursive(item.id, item_path, max_depth - 1)
      files.extend(subfiles)
    elif item.type == "file":
      print(f"Found file: {item_path}", flush=True)
      files.append({"id": item.id, "name": item.name, "path": item_path})

  return files


async def load_documents_from_box(knowledge: Knowledge, max_docs: int = MAX_DOCUMENTS):
  global box
  folder_id = environ.get("BOX_FOLDER_ID", "0")
  folder_path = environ.get("BOX_FOLDER_PATH", "docs")

  # If a folder path is specified, resolve it to an ID
  if folder_path:
    print(f"Looking for folder path: {folder_path}", flush=True)
    resolved_id = await find_folder_by_path(folder_path)
    if resolved_id:
      folder_id = resolved_id
      print(f"Resolved folder path '{folder_path}' to ID: {folder_id}", flush=True)
    else:
      print(f"Could not resolve folder path: {folder_path}, listing root contents:", flush=True)
      root_items = await box.list_folder_items("0")
      for item in root_items.entries:
        print(f"  - {item.type}: {item.name} (id: {item.id})", flush=True)
      return 0

  print(f"Loading documents from Box folder: {folder_id}", flush=True)
  files = await list_files_recursive(folder_id)

  if max_docs > 0:
    print(f"Found {len(files)} files in Box, loading up to {max_docs}", flush=True)
    files = files[:max_docs]
  else:
    print(f"Found {len(files)} files in Box, loading all", flush=True)

  count = 0
  for file in files:
    try:
      text_content = await box.extract_text_representation(file["id"])
      if text_content and text_content.strip():
        await knowledge.add_text(
          document_name=file["path"],
          text=text_content,
          content_type="text/plain",
        )
        count += 1
        print(f"Loaded document: {file['path']}", flush=True)
      else:
        print(f"No text content for: {file['path']}", flush=True)
    except Exception as e:
      print(f"Failed to load document {file['path']}: {e}", flush=True)

  return count


async def refresh_knowledge():
  global knowledge_tool
  new_knowledge = create_knowledge()
  count = await load_documents_from_box(new_knowledge)
  knowledge_tool.knowledge = new_knowledge
  return count


async def periodic_refresh():
  while True:
    await asyncio.sleep(REFRESH_INTERVAL_SECONDS)
    try:
      count = await refresh_knowledge()
      print(f"Refreshed knowledge base with {count} documents", flush=True)
    except Exception as e:
      print(f"Failed to refresh knowledge: {e}", flush=True)


@app.post("/refresh")
async def refresh_endpoint():
  count = await refresh_knowledge()
  return {"status": "ok", "documents_loaded": count}


async def main(node: Node):
  global knowledge_tool, box

  box = Box()
  knowledge = create_knowledge()
  knowledge_tool = KnowledgeTool(knowledge=knowledge, name="search_autonomy_docs")

  # Create the GitHub issue tool
  github_tool = Tool(create_github_issue)

  await Agent.start(
    node=node,
    name="autonomy-docs",
    instructions=INSTRUCTIONS,
    model=Model("claude-sonnet-4-v1", max_tokens=256),
    tools=[knowledge_tool, github_tool],
    context_summary={
      "floor": 20,
      "ceiling": 30,
      "model": Model("claude-sonnet-4-v1"),
    },
    voice={
      "voice": "alloy",
      "instructions": VOICE_INSTRUCTIONS,
      "vad_threshold": 0.7,
      "vad_silence_duration_ms": 700,
    },
  )

  count = await load_documents_from_box(knowledge)
  print(f"Loaded {count} documents from Box", flush=True)

  asyncio.create_task(periodic_refresh())


Node.start(main, http_server=HttpServer(app=app))
