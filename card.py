class Card:
    """定义单张字牌的类"""
    LOWER_CHARS = {1: '一', 2: '二', 3: '三', 4: '四', 5: '五', 6: '六', 7: '七', 8: '八', 9: '九', 10: '十'}
    UPPER_CHARS = {1: '壹', 2: '贰', 3: '叁', 4: '肆', 5: '伍', 6: '陆', 7: '柒', 8: '捌', 9: '玖', 10: '拾'}

    def __init__(self, value, is_upper):
        self.value = value
        self.is_upper = is_upper
        self.is_red = value in [2, 7, 10]

    @property
    def char(self):
        """牌面汉字(不带颜色标记)"""
        chars = self.UPPER_CHARS if self.is_upper else self.LOWER_CHARS
        return chars[self.value]

    def __str__(self):
        char = self.char
        color = "🔴" if self.is_red else "⚫"
        return f"{color}{char}"

def generate_deck():
    """生成一副完整的 80 张牌"""
    deck = []
    for value in range(1, 11):
        for is_upper in [False, True]:
            for _ in range(4):
                deck.append(Card(value, is_upper))
    return deck

if __name__ == "__main__":
    my_deck = generate_deck()
    print(f"牌堆总数: {len(my_deck)} 张")
    deck_str = [str(card) for card in my_deck]
    print("所有的牌：", ", ".join(deck_str))