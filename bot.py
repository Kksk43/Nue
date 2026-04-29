import nonebot
from nonebot.adapters.onebot.v11 import Adapter as OneBotAdapter

nonebot.init()

driver = nonebot.get_driver()
driver.register_adapter(OneBotAdapter)

nonebot.load_from_toml("pyproject.toml", encoding="utf-8")
import core


if __name__ == "__main__":
    nonebot.run()
