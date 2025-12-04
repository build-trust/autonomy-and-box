from box_sdk_gen import BoxClient, BoxCCGAuth, CCGConfig, BoxSDKError

from asyncio import sleep, to_thread
from os import environ
from requests import get


class Box:
  _patched_connection_pool = False

  def __init__(self):
    self.client = BoxClient(
      auth=BoxCCGAuth(
        config=CCGConfig(
          client_id=environ["BOX_CLIENT_ID"],
          client_secret=environ["BOX_CLIENT_SECRET"],
          enterprise_id=environ["BOX_ENTERPRISE_ID"],
        )
      )
    )

    if not Box._patched_connection_pool:
      patch_connection_pool(maxsize=100)
      Box._patched_connection_pool = True

  async def extract_text_representation(self, file_id: str) -> str:
    return await self.box_call(box_file_download_content, self.client, file_id)

  async def list_folder_items(self, folder_id: str):
    f = self.client.folders.get_folder_items
    return await self.box_call(f, folder_id)

  async def box_call(self, func, *args, **kwargs):
    for attempt in range(3):
      try:
        return await to_thread(func, *args, **kwargs)
      except Exception as e:
        if attempt == 2:
          raise e

        if not hasattr(e, "response_info"):
          raise e

        if not hasattr(e.response_info, "status_code"):
          raise e

        status_code = e.response_info.status_code
        if status_code != 429:
          raise e

        retry_after = e.response_info.headers.get("retry-after", 60)
        await sleep(retry_after)


def patch_connection_pool(**constructor_kwargs):
  from urllib3 import connectionpool, poolmanager

  class ConnectionPool(connectionpool.HTTPSConnectionPool):
    def __init__(self, *args, **kwargs):
      kwargs.update(constructor_kwargs)
      super(ConnectionPool, self).__init__(*args, **kwargs)

  poolmanager.pool_classes_by_scheme["https"] = ConnectionPool


def box_file_download_content(client: BoxClient, file_id: str) -> str:
  """Download the raw file content directly from Box."""
  content_stream = client.downloads.download_file(file_id)
  content_bytes = content_stream.read()
  return content_bytes.decode("utf-8")


def _do_request(box_client: BoxClient, url: str):
  try:
    access_token = box_client.auth.retrieve_token().access_token
  except BoxSDKError as e:
    raise e

  response = get(url, headers={"Authorization": f"Bearer {access_token}"})
  response.raise_for_status()
  return response.content
