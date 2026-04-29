from nonebot import require
require("nonebot_plugin_alconna")
import nonebot_plugin_alconna as alconna

import re
from typing import Tuple, List


def process_domain_dots(text):
    """
    Checks if the input string contains domain names.
    If so, replaces dots in those domain names with Chinese full stops (ideographic periods).
    
    Args:
        text (str): The input string.
        
    Returns:
        str: The processed string.
    """
    # Regular expression pattern for domain names
    # Matches format: at least one character, followed by a dot and a TLD of at least two letters
    domain_pattern = r'[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?(\.[a-zA-Z0-9]([a-zA-Z0-9\-]{0,61}[a-zA-Z0-9])?)*\.[a-zA-Z]{2,}'
    
    # Use regex to find all domain names and replace dots with Chinese full stops
    return re.sub(domain_pattern, lambda m: m.group(0).replace('.', '。'), text)


def process_markdown_resources(text, start_id=0):
    pattern = re.compile(r'!\[(.*?)\]\((.*?)\)')
    
    resources_dict = {}
    counter = [int(start_id)]  # Use a list to allow modification inside nested function
    
    def replace_func(match):
        alt = match.group(1)
        url = match.group(2)
        
        # Store resource info
        resources_dict[f'{alt}{counter[0]}'] = {'alt': alt, 'url': url}
        
        # Return the replaced text
        counter[0] += 1
        ext = 'png' if alt == 'image' else ('wav' if alt == 'audio' else 'mp4') 
        return f'![{alt}]({counter[0]-1}.{ext})'
    
    new_text = pattern.sub(replace_func, text)
    
    return new_text, resources_dict


async def stream_split_and_extract(
    last_chunk: str,
    chunk: str,
    is_process_domain_dots: bool = True,
    resources_dict: dict = None,
    is_final: bool = False
) -> Tuple[alconna.UniMessage, str, str, str, int]:
    """
    Extracts and splits content from streaming text.
    """
    pattern = r'!\[([^\]]*)\]\(([^)]+)\)'

    last_end = 0
    ori_text = ""
    resource_count = 0
    result_uni_msg = alconna.UniMessage()
    
    # Use only the last part of last_chunk as context for domain matching
    domain_context = last_chunk[:8]  # Specifically used for domain name detection
    
    for match in re.finditer(pattern, chunk):
        # Add text before the current image/resource
        if match.start() > last_end:
            text_content = chunk[last_end:match.start()]
            if text_content:
                ori_text += text_content
                # Process text using domain context
                processed_text = process_domain_dots(domain_context + text_content)[len(domain_context):] if is_process_domain_dots else text_content
                result_uni_msg += alconna.UniMessage.text(processed_text)
                # Update domain context (keep last 8 characters)
                domain_context = (domain_context + text_content)[-8:]

        # Skip if resources_dict is not provided
        if not resources_dict:
            continue

        # Parse resource URL
        alt = match.group(1)
        split_tmp = match.group(2).split('.')
        ext = split_tmp[-1]
        alt_description = ""

        # Attempt to correct type based on file extension
        if alt not in ('image', 'audio', 'video'):
            alt_description = f"{alt}:"
            alt = 'image' if ext == 'png' else ('audio' if ext == 'wav' else 'video')

        # Skip if the resource key is not found in resources_dict
        if f"{alt}{split_tmp[0]}" not in resources_dict:
            continue

        url = resources_dict[f"{alt}{split_tmp[0]}"]['url']

        # Add resource description if present
        if alt_description:
            ori_text += alt_description
            result_uni_msg += alconna.UniMessage.text(alt_description)

        resource_count += 1
        ori_text += f"![{alt}]({url})"
        if alt == 'image':
            result_uni_msg += alconna.UniMessage.image(url=url)
        elif alt == 'audio':
            result_uni_msg += alconna.UniMessage.audio(url=url)
        elif alt == 'video':
            result_uni_msg += alconna.UniMessage.video(url=url)
        
        last_end = match.end()

    # No remaining text
    if last_end >= len(chunk):
        return result_uni_msg, domain_context[:8], '', ori_text, resource_count

    # Handle final trailing segment
    remaining_chunk = chunk[last_end:]
    if is_final:
        ori_text += remaining_chunk
        processed_text = process_domain_dots(domain_context + remaining_chunk)[len(domain_context):] if is_process_domain_dots else remaining_chunk
        result_uni_msg += alconna.UniMessage.text(processed_text)
        return result_uni_msg, '', '', ori_text, resource_count

    # Handle non-final remaining text
    if '!' == remaining_chunk[-1]:
        ori_text += remaining_chunk[:-1]
        processed_text = process_domain_dots(domain_context + remaining_chunk[:-1])[len(domain_context):] if is_process_domain_dots else remaining_chunk[:-1]
        result_uni_msg += alconna.UniMessage.text(processed_text)
        new_last_chunk = ''
        new_chunk = '!'

    else:
        index = remaining_chunk.rfind('![')
        if index == -1 or index < len(remaining_chunk) - 32:
            ori_text += remaining_chunk
            processed_text = process_domain_dots(domain_context + remaining_chunk)[len(domain_context):] if is_process_domain_dots else remaining_chunk
            result_uni_msg += alconna.UniMessage.text(processed_text)
            new_last_chunk = (domain_context + remaining_chunk)[-8:]
            new_chunk = ''

        else:
            ori_text += remaining_chunk[:index]
            processed_text = process_domain_dots(domain_context + remaining_chunk[:index])[len(domain_context):] if is_process_domain_dots else remaining_chunk[:index]
            result_uni_msg += alconna.UniMessage.text(processed_text)
            new_last_chunk = ''
            new_chunk = remaining_chunk[index:]
    
    return result_uni_msg, new_last_chunk[:8], new_chunk, ori_text, resource_count
