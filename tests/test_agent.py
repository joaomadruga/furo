"""The conversation agent with a scripted model: deepagents, memory and permissions are the real ones."""
from langchain_core.language_models.fake_chat_models import GenericFakeChatModel
from langchain_core.messages import AIMessage

from furo.schemas import MemoryUpdate, Topic


class ScriptedModel(GenericFakeChatModel):
    seen: list = []

    def bind_tools(self, tools, **k):
        return self

    def _generate(self, messages, *a, **k):
        self.seen.append(messages)
        return super()._generate(messages, *a, **k)


def call(name, **args):
    return AIMessage("", tool_calls=[{"name": name, "args": args, "id": name}])


async def test_memory_tools_and_permission(n, drain):
    from furo.whatsapp import Incoming
    n.receive(Incoming(phone="55", id="1", kind="text", text="hi"), "1")
    await drain(n)
    reader_id = n.db.one("SELECT id FROM readers")["id"]
    await n.memory.apply(reader_id, MemoryUpdate(changed=True, profile="# Leitor\n- Trabalha com padaria.", topics=[Topic(slug="Robôs", description="o que acha de robôs", content="- Adora robô de cozinha.")]))
    await n.memory.ensure("other")
    n.db.run("UPDATE readers SET onboarding_status='done'")
    m = ScriptedModel(seen=[], messages=iter([call("read_file", file_path="/memories/topics/robos.md"),
                                          call("write_file", file_path="/memories/profile.md", content="invadido"),
                                          call("search_news", query="robôs"), AIMessage("A Lumen abriu o código, segundo a.com.")]))
    n.llm.chat = lambda role, max_tokens=0: m
    n.receive(Incoming(phone="55", id="2", kind="text", text="novidade de robô?"), "2")
    await drain(n)
    assert n.whatsapp.sent[-1][1][0] == "A Lumen abriu o código, segundo a.com."
    system = str(m.seen[0][0].content)
    assert "Trabalha com padaria" in system and "/memories/topics/robos.md: o que acha de robôs" in system
    assert "Adora robô de cozinha" not in system  # only enters when the agent opens the file
    tool_results = {x.name: str(x.content) for x in m.seen[-1] if x.type == "tool"}
    assert "Adora robô de cozinha" in tool_results["read_file"]
    assert "Lumen" in tool_results["search_news"]
    assert "padaria" in await n.memory.read(reader_id, "/profile.md")


async def test_forget_and_isolation(n):
    await n.memory.apply("a", MemoryUpdate(changed=True, topics=[Topic(slug="x", description="d", content="secret")]))
    assert await n.memory.read("b", "/topics/x.md") is None
    await n.memory.apply("a", MemoryUpdate(changed=True, forget=["x"]))
    assert await n.memory.read("a", "/topics/x.md") is None and "topics/x" not in await n.memory.read("a", "/index.md")


def test_the_agents_read_the_name_of_the_product(n):
    """The database keeps the old name in its rows; the notes and the welcome are written from this conversation."""
    reader, _ = n.db.reader("55")
    n.db.say(reader["id"], "furo", "Oi")
    n.db.say(reader["id"], "reader", "Oi, nino")
    assert [m["role"] for m in n.db.conversation(reader["id"], 5)] == ["nino", "reader"]
