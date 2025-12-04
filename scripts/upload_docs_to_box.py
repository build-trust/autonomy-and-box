#!/usr/bin/env python3
"""
Script to download Autonomy documentation from llms.txt and upload to Box.

Usage:
  export BOX_CLIENT_ID="your_client_id"
  export BOX_CLIENT_SECRET="your_client_secret"
  export BOX_ENTERPRISE_ID="your_enterprise_id"
  python upload_docs_to_box.py

This will:
1. Fetch https://autonomy.computer/docs/llms.txt
2. Parse all markdown file URLs from it
3. Download each markdown file
4. Create a folder called "autonomy-docs" in Box (if it doesn't exist)
5. Upload all markdown files to that folder
"""

import re
import httpx
from pathlib import Path
from os import environ
from box_sdk_gen import BoxClient, BoxCCGAuth, CCGConfig


LLMS_TXT_URL = "https://autonomy.computer/docs/llms.txt"
BOX_FOLDER_NAME = "docs"


def get_box_client() -> BoxClient:
  """Create and return a Box client using CCG authentication."""
  return BoxClient(
    auth=BoxCCGAuth(
      config=CCGConfig(
        client_id=environ["BOX_CLIENT_ID"],
        client_secret=environ["BOX_CLIENT_SECRET"],
        enterprise_id=environ["BOX_ENTERPRISE_ID"],
      )
    )
  )


def fetch_llms_txt() -> str:
  """Fetch the llms.txt file content."""
  print(f"Fetching {LLMS_TXT_URL}...")
  with httpx.Client() as client:
    response = client.get(LLMS_TXT_URL)
    response.raise_for_status()
    return response.text


def parse_markdown_links(llms_txt: str) -> list[tuple[str, str]]:
  """Parse markdown links from llms.txt and return list of (title, url) tuples."""
  # Match markdown links like [Title](https://...*.md)
  pattern = r"\[([^\]]+)\]\((https://[^\)]+\.md)\)"
  links = re.findall(pattern, llms_txt)
  print(f"Found {len(links)} markdown links")
  return links


def download_markdown_file(url: str) -> str:
  """Download a markdown file and return its content."""
  with httpx.Client() as client:
    response = client.get(url)
    response.raise_for_status()
    return response.text


def find_or_create_folder(client: BoxClient, folder_name: str, parent_id: str = "0") -> str:
  """Find or create a folder in Box and return its ID."""
  # Check if folder already exists
  items = client.folders.get_folder_items(parent_id)
  for item in items.entries:
    if item.type == "folder" and item.name == folder_name:
      print(f"Found existing folder '{folder_name}' with ID: {item.id}")
      return item.id

  # Create new folder
  folder = client.folders.create_folder(folder_name, parent={"id": parent_id})
  print(f"Created new folder '{folder_name}' with ID: {folder.id}")
  return folder.id


def clear_folder(client: BoxClient, folder_id: str):
  """Delete all files in a folder."""
  items = client.folders.get_folder_items(folder_id)
  for item in items.entries:
    if item.type == "file":
      print(f"  Deleting existing file: {item.name}")
      client.files.delete_file_by_id(item.id)


def upload_file_to_box(client: BoxClient, folder_id: str, filename: str, content: str):
  """Upload a file to Box."""
  from io import BytesIO
  from box_sdk_gen import UploadFileAttributes, UploadFileAttributesParentField

  content_bytes = content.encode("utf-8")
  content_stream = BytesIO(content_bytes)

  # Check if file already exists
  items = client.folders.get_folder_items(folder_id)
  for item in items.entries:
    if item.type == "file" and item.name == filename:
      # Update existing file
      content_stream.seek(0)
      client.uploads.upload_file_version(item.id, content_stream)
      print(f"  Updated: {filename}")
      return

  # Upload new file
  attributes = UploadFileAttributes(
    name=filename,
    parent=UploadFileAttributesParentField(id=folder_id),
  )
  client.uploads.upload_file(attributes, content_stream)
  print(f"  Uploaded: {filename}")


def sanitize_filename(title: str) -> str:
  """Convert a title to a safe filename."""
  # Replace problematic characters
  filename = title.replace("/", "-").replace("\\", "-").replace(":", "-")
  filename = re.sub(r"[<>:\"|?*]", "", filename)
  filename = filename.strip()
  if not filename.endswith(".md"):
    filename += ".md"
  return filename


def main():
  # Verify environment variables
  required_vars = ["BOX_CLIENT_ID", "BOX_CLIENT_SECRET", "BOX_ENTERPRISE_ID"]
  missing = [var for var in required_vars if var not in environ]
  if missing:
    print(f"Error: Missing environment variables: {', '.join(missing)}")
    return 1

  # Initialize Box client
  print("Connecting to Box...")
  client = get_box_client()

  # Fetch and parse llms.txt
  llms_txt = fetch_llms_txt()
  links = parse_markdown_links(llms_txt)

  if not links:
    print("No markdown links found in llms.txt")
    return 1

  # Find or create the autonomy-docs folder
  folder_id = find_or_create_folder(client, BOX_FOLDER_NAME)

  # Optionally clear existing files
  print("Clearing existing files in folder...")
  clear_folder(client, folder_id)

  # Download and upload each markdown file
  print(f"\nDownloading and uploading {len(links)} documents...")
  success_count = 0
  error_count = 0

  for title, url in links:
    try:
      # Download the markdown file
      content = download_markdown_file(url)

      # Create a safe filename from the title
      filename = sanitize_filename(title)

      # Upload to Box
      upload_file_to_box(client, folder_id, filename, content)
      success_count += 1

    except Exception as e:
      print(f"  Error processing '{title}': {e}")
      error_count += 1

  print(f"\nComplete! Uploaded {success_count} files, {error_count} errors")
  print(f"Box folder: {BOX_FOLDER_NAME} (ID: {folder_id})")

  return 0


if __name__ == "__main__":
  exit(main())
