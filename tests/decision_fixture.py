"""Complete user-decision filing fields for continuation fixtures."""


def complete_user_decision(item):
    return {**item, 'entry': 'record', 'author_role': 'user',
            'decision_record': {'scope': {'area': 'example'}, 'title': 'Pending choice',
                                'text': item['context'], 'options': item.get('choices', ['approve', 'decline']),
                                'why': 'The user must choose before this action proceeds.'}}
