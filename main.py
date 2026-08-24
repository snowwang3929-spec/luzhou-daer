# ==========================================
# 泸州大二(老八开) - 游戏入口
# ==========================================
# 运行: python main.py
# 支持:
#   - 1 人类玩家 + 2 AI
#   - 多局累计积分, 胡牌者当庄
#   - 中文 Windows 控制台编码自动修复
# ==========================================

import sys
import os


def fix_console_encoding():
    """修复中文 Windows 控制台 GBK 编码导致的 emoji/中文打印崩溃"""
    if sys.platform.startswith("win"):
        try:
            sys.stdout.reconfigure(encoding="utf-8")
        except Exception:
            pass
        try:
            sys.stderr.reconfigure(encoding="utf-8")
        except Exception:
            pass
        # 同时设置环境变量, 防止子进程乱码
        os.environ["PYTHONIOENCODING"] = "utf-8"


def show_menu():
    print("=" * 50)
    print("         泸 州 大 二  (老八开)")
    print("=" * 50)
    print("  1. 开始游戏 (你是玩家1, 对战2个AI)")
    print("  2. 你是玩家2")
    print("  3. 你是玩家3")
    print("  4. 纯AI观战模式 (3个AI自动打)")
    print("  0. 退出")
    print("=" * 50)


def main():
    fix_console_encoding()
    show_menu()

    while True:
        try:
            choice = input("请选择: ").strip()
        except (EOFError, KeyboardInterrupt):
            print("\n再见!")
            return

        if choice == "0":
            print("再见!")
            return

        if choice in ("1", "2", "3"):
            human_id = int(choice)
            try:
                rounds = input("玩几局? (默认3局, 直接回车): ").strip()
                total_rounds = int(rounds) if rounds else 3
                if total_rounds <= 0:
                    total_rounds = 1
            except ValueError:
                total_rounds = 3

            from game_core import GameCore
            game = GameCore(human_id=human_id, total_rounds=total_rounds)
            game.run()
            break

        elif choice == "4":
            try:
                rounds = input("观战几局? (默认3局, 直接回车): ").strip()
                total_rounds = int(rounds) if rounds else 3
                if total_rounds <= 0:
                    total_rounds = 1
            except ValueError:
                total_rounds = 3
            from game_core import GameCore
            # 纯 AI 观战: 没有人类玩家
            game = GameCore(human_id=0, total_rounds=total_rounds)
            game.run()
            break

        else:
            print("无效选择, 请重试!")


if __name__ == "__main__":
    main()
