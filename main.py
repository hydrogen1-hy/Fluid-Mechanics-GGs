import io
import os
import sys

import discord
from discord import app_commands

import calc


class Bot(discord.Client):
    def __init__(self):
        super().__init__(intents=discord.Intents.default())
        self.tree = app_commands.CommandTree(self)

    async def setup_hook(self):
        guild = os.environ.get("GUILD_ID", "").strip()
        if guild:                                        
            server = discord.Object(id=int(guild))
            self.tree.copy_global_to(guild=server)
            await self.tree.sync(guild=server)
        else:                                             
            await self.tree.sync()

    async def on_ready(self):
        print(f"Logged in as {self.user} - pump calculator ready")


bot = Bot()
tree = bot.tree
VELOCITY = app_commands.Range[float, 0.1, 10.0]


async def reply(inter, text):
    """post text as an embed"""
    if len(text) <= 1900:
        await inter.response.send_message(f"```\n{text}\n```")
    else:
        await inter.response.send_message(file=discord.File(io.BytesIO(text.encode()), "result.txt"))


@tree.command(description="Main Commands")
async def summary(inter: discord.Interaction):
    await reply(inter, calc.summary())


@tree.command(description="1: pipe sizes and losses; enter a velocity.")
@app_commands.describe(velocity="Design velocity in m/s")
async def task1(inter: discord.Interaction, velocity: VELOCITY = None):
    await reply(inter, calc.task1(velocity))


@tree.command(description="2: operating points + pumps needed + power")
@app_commands.describe(velocity="Design velocity in m/s (empty = recommended design)")
async def task2(inter: discord.Interaction, velocity: VELOCITY = None):
    await reply(inter, calc.task2(velocity))


@tree.command(description="3: capital + electricity cost + cheapest design")
async def task3(inter: discord.Interaction):
    await reply(inter, calc.task3())


@tree.command(description="4: NPSH available vs required, Cavitation Check")
@app_commands.describe(velocity="Design velocity in m/s (empty = recommended design)")
async def task4(inter: discord.Interaction, velocity: VELOCITY = None):
    await reply(inter, calc.task4(velocity))


@tree.command(description="5: HGL, EGL @ Peak Flow")
@app_commands.describe(velocity="Design velocity in m/s (empty = recommended design)")
async def task5(inter: discord.Interaction, velocity: VELOCITY = None):
    await reply(inter, calc.task5(velocity))


if __name__ == "__main__":
    token = os.environ.get("DISCORD_TOKEN", "").strip()
    if not token:
        sys.exit("Set the DISCORD_TOKEN environment variable first.")
    bot.run(token)
