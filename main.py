
from agent.graph import agent


def main():
    print("=" * 50)
    print("新疆农作物遥感分类智能体 CropAgent")
    print("输入 exit 退出")
    print("=" * 50)

    while True:
        user_input = input("\n请输入任务：").strip()

        if user_input.lower() == "exit":
            print("CropAgent 已退出。")
            break

        if not user_input:
            continue

        try:
            # 将用户的自然语言任务交给智能体
            result = agent.invoke({
                "messages": [
                    {"role": "user", "content": user_input}
                ]
            })

            # 展示工具调用结果
            for message in result["messages"]:
                if getattr(message, "type", "") == "tool":
                    print("\n[工具执行结果]")
                    print(message.content)

            # 展示智能体最终回答
            print("\n[CropAgent]")
            print(result["messages"][-1].content)

        except Exception as e:
            print("\n任务执行失败：", e)


if __name__ == "__main__":
    main()
