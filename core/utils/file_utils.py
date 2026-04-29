import os
import time
import shutil
import requests

from nonebot import require
require("nonebot_plugin_alconna")
import nonebot_plugin_alconna as alconna

from . import TencentAudioConverter

tac = TencentAudioConverter()


async def download_file(url: str, local_path: str, file_type: str = "file", ret_size_limit: int = -1) -> bytes | None:
    """
    Downloads any file from the given URL to a local path.

    Args:
        url (str): The URL of the file.
        local_path (str): The local path where the file will be saved, including the filename and extension.
                          Examples: "downloads/my_file.mp3", "images/pic.jpg", "documents/doc.pdf"
        file_type (str, optional): A descriptive type of the file, used for printing user-friendly messages.
                                   Examples: "audio", "image", "video", "document", etc. Defaults to "file".
        ret_size_limit (int, optional): Limits the size (in bytes) of the returned file data. 
                                        If the file exceeds this limit, the function returns None. 
                                        Default is -1 (no limit).

    Returns:
        bytes | None: Returns None if the download fails; otherwise, returns the file's bytes if the file size 
                      does not exceed ret_size_limit.
    """
    # Ensure the target directory exists
    directory = os.path.dirname(local_path)
    if directory and not os.path.exists(directory):
        try:
            os.makedirs(directory)
            print(f"Created directory: {directory}")
        except OSError as e:
            print(f"Error: Failed to create directory {directory} - {e}")
            return None

    try:
        response = requests.get(url, stream=True)
        response.raise_for_status()  # Check if the HTTP request was successful (2xx status code)

        total_size = int(response.headers.get('content-length', 0))
        block_size = 1024  # 1 KB

        # Used to store all byte data
        file_data = bytearray() if (ret_size_limit == -1 or total_size < ret_size_limit) else None

        with open(local_path, 'wb') as f:
            for chunk in response.iter_content(chunk_size=block_size):
                if chunk:  # Filter out keep-alive empty chunks
                    f.write(chunk)
                    if file_data is not None and len(file_data) < ret_size_limit:
                        file_data.extend(chunk)
                    else:
                        file_data = None

        print(f"{file_type} successfully downloaded to: {local_path}")
        return bytes(file_data) if file_data is not None else None

    except requests.exceptions.RequestException as e:
        print(f"Download failed ({file_type} request error): {e}")
        return None
    except IOError as e:
        print(f"Download failed ({file_type} file write error): {e}")
        return None
    except Exception as e:
        print(f"An unknown error occurred while downloading {file_type}: {e}")
        return None


async def handle_unimessage_with_media(adapter_name: str, user_dir: str, uni_msg: alconna.UniMessage, record_raw=False):
    media_type_str_map = {
        alconna.Image: "image",
        alconna.Voice: "audio",
        alconna.Audio: "audio",
        alconna.Video: "video"
    }
    for seg in uni_msg:
        if not isinstance(seg, alconna.uniseg.segment.Media):
            continue

        media_type_name = media_type_str_map[seg.__class__]

        if adapter_name == 'onebotv11':
            if isinstance(seg, alconna.Voice):
                seg.name = seg.origin.data['file'].removesuffix(".amr") + ".mp3"
                seg.name = f"{hex(int(time.time() * 100000))[2:]}_{seg.name}"
                seg.path = os.path.abspath(f"{user_dir}/{media_type_name}/{seg.name}")
                seg.mimetype = 'audio/mp3'
                tmp_path = seg.path.removesuffix(".mp3") + ".silk"
                for _ in range(10):
                    if os.path.exists(seg.origin.data['path']):
                        break
                    time.sleep(0.2)
                if not os.path.exists(seg.origin.data['path']):
                    uni_msg.remove(seg)
                    continue
                if not os.path.exists(tmp_path):
                    os.makedirs(os.path.dirname(tmp_path), exist_ok=True)
                shutil.copy2(seg.origin.data['path'], tmp_path)
                if record_raw:
                    seg.raw = tac.from_silk(tmp_path, seg.path)[0]
                else:
                    tac.from_silk(tmp_path, seg.path)[0]
                if os.path.exists(tmp_path):
                    os.remove(tmp_path)
            else:
                seg.name = seg.origin.data['file']
                seg.name = f"{hex(int(time.time() * 100000))[2:]}_{seg.name}"
                seg.path = os.path.abspath(f"{user_dir}/{media_type_name}/{seg.name}")
                if record_raw:
                    seg.raw = await download_file(seg.url, seg.path, 1 << 26)
                else:
                    await download_file(seg.url, seg.path, 1 << 26)
            seg.url = None
            continue

        seg.name = f"{hex(int(time.time() * 100000))[2:]}_{seg.name}"
        if isinstance(seg, alconna.Voice):
            seg.name = seg.name.removesuffix(".amr") + ".silk"

        seg.path = os.path.abspath(f"{user_dir}/{media_type_name}/{seg.name}")
        if record_raw:
            seg.raw = await download_file(seg.url, seg.path, 1 << 26)
        else:
            await download_file(seg.url, seg.path, 1 << 26)
        seg.url = None

        if isinstance(seg, alconna.Voice):
            if record_raw:
                seg.raw = tac.from_silk(seg.path, seg.path.removesuffix(".silk") + ".mp3")[0]
            else:
                tac.from_silk(seg.path, seg.path.removesuffix(".silk") + ".mp3")[0]
            if os.path.exists(seg.path):
                os.remove(seg.path)
            seg.name = seg.name.removesuffix(".silk") + ".mp3"
            seg.path = seg.path.removesuffix(".silk") + ".mp3"
            seg.mimetype = 'audio/mp3'

    return uni_msg
