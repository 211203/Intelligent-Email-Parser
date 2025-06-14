import aiofiles

async def read_file_content(file_path: str) -> str:
    async with aiofiles.open(file_path, mode='r') as f:
        return await f.read()
