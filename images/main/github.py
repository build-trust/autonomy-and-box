import httpx
from os import environ


# GitHub configuration
GITHUB_TOKEN = environ.get("GITHUB_TOKEN", "")
GITHUB_REPO = environ.get("GITHUB_REPO", "")  # format: "owner/repo"


async def create_github_issue(title: str, body: str, labels: str = "") -> str:
  """
  Create a GitHub issue in the configured repository.

  Args:
    title: The title of the issue
    body: The detailed description of the issue
    labels: Comma-separated list of labels to apply (optional)

  Returns:
    A message indicating success or failure with the issue URL
  """
  if not GITHUB_TOKEN:
    return "Error: GitHub token not configured. Please set the GITHUB_TOKEN environment variable."

  if not GITHUB_REPO:
    return "Error: GitHub repository not configured. Please set the GITHUB_REPO environment variable (format: owner/repo)."

  url = f"https://api.github.com/repos/{GITHUB_REPO}/issues"

  headers = {
    "Authorization": f"Bearer {GITHUB_TOKEN}",
    "Accept": "application/vnd.github+json",
    "X-GitHub-Api-Version": "2022-11-28",
  }

  data = {
    "title": title,
    "body": body,
  }

  if labels:
    data["labels"] = [label.strip() for label in labels.split(",") if label.strip()]

  try:
    async with httpx.AsyncClient() as client:
      response = await client.post(url, headers=headers, json=data)

      if response.status_code == 201:
        issue_data = response.json()
        return f"Successfully created issue #{issue_data['number']}: {issue_data['html_url']}"
      else:
        error_msg = response.json().get("message", response.text)
        return f"Failed to create issue: {error_msg} (status: {response.status_code})"

  except Exception as e:
    return f"Error creating GitHub issue: {str(e)}"
