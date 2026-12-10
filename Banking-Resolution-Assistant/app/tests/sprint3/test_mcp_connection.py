import asyncio
from app.agents.mcp_client import get_scoped_tools


async def main():
    investigator_tools, resolver_tools, decision_tools = (
        await get_scoped_tools()
    )

    print("\nINVESTIGATION TOOLS")
    for tool in investigator_tools:
        print(tool.name, "-", tool.description)

    print("\nWRITE / RESOLUTION TOOLS")
    for tool in resolver_tools:
        print(tool.name, "-", tool.description)

    print("\nDECISION TOOLS")
    for tool in decision_tools:
        print(tool.name, "-", tool.description)


if __name__ == "__main__":
    asyncio.run(main())