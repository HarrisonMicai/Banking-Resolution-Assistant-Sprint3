import asyncio

from app.agents.mcp_client import get_scoped_tools
from app.agents.model_factory import get_chat_model

from app.agents.investigation_agent import build_investigation_agent
from app.agents.write_agent import build_write_agent


async def main():
    investigator_tools, resolver_tools, decision_tools = (
        await get_scoped_tools()
    )

    model = get_chat_model()

    investigator = build_investigation_agent(
        model,
        investigator_tools
    )

    resolver = build_write_agent(
        model,
        resolver_tools
    )

    # Test the Investigator
    investigation = await investigator.ainvoke({
        "messages": [
            {
                "role": "user",
                "content": (
                    "Investigate test complaint ID TEST-001. "
                    "Retrieve the complaint details and relevant "
                    "approved policy evidence using your available tools. "
                    "Do not invent missing information."
                )
            }
        ]
    })

    print("\n--- INVESTIGATION RESULT ---")
    for message in investigation["messages"]:
        print(message.content)

    # Test the Write Agent using the investigation output
    findings = investigation["messages"][-1].content

    draft = await resolver.ainvoke({
        "messages": [
            {
                "role": "user",
                "content": (
                    "Create a non-binding resolution draft based on "
                    "these investigation findings:\n\n"
                    f"{findings}"
                )
            }
        ]
    })

    print("\n--- WRITE AGENT RESULT ---")
    for message in draft["messages"]:
        print(message.content)


if __name__ == "__main__":
    asyncio.run(main())