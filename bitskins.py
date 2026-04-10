import requests
import json

headers = {
    'accept': 'application/json',
    'accept-language': 'ru,ru-RU;q=0.9,en-US;q=0.8,en;q=0.7',
    'cache-control': 'no-cache',
    'origin': 'https://bitskins.com',
    'pragma': 'no-cache',
    'priority': 'u=1, i',
    'sec-ch-ua': '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-site',
    'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Mobile Safari/537.36',
}

json_data = {}

response = requests.post('https://api.bitskins.com/market/search/home/730', headers=headers, json=json_data)

print(json.dumps(response.json(), indent=4))

# RESPONSE
# {
#     "counter": {
#         "total": 1386429,
#         "filtered": 1386429
#     },
#     "list": [
#         {
#             "id": "6770877",
#             "asset_id": "49039891779",
#             "skin_id": 6298,
#             "bot_id": 374,
#             "price": 190000,
#             "float_id": "13835668046449425732",
#             "tradehold": 0,
#             "stickers": [
#                 {
#                     "name": "Sticker | Astralis (Holo) | 2020 RMR",
#                     "skin_id": 4088,
#                     "class_id": "4302203208"
#                 },
#                 {
#                     "name": "Sticker | Stone Scales (Foil)",
#                     "skin_id": 1772,
#                     "class_id": "4141780341"
#                 }
#             ],
#             "sticker_counter": 2,
#             "ss": -1,
#             "status": 2,
#             "created_at": "2026-01-16T16:21:25.408Z",
#             "bumped_at": "2026-04-09T22:07:59.000Z",
#             "name": "StatTrak\u2122 M4A1-S | Cyrex (Field-Tested)",
#             "class_id": "697056447",
#             "skin_status": 1,
#             "discount": 19,
#             "suggested_price": 235090,
#             "category_id": 3,
#             "collection_id": [
#                 6
#             ],
#             "container_id": [
#                 108
#             ],
#             "exterior_id": 3,
#             "paint_id": 656,
#             "type_id": 3,
#             "typesub_id": 42,
#             "quality_id": 6,
#             "bot_steam_id": "76561198277289003"
#         },
#         {
#             "id": "6770876",
#             "asset_id": "49039891792",
#             "skin_id": 17700,
#             "bot_id": 374,
#             "price": 130000,
#             "float_id": "9830302705143963993",
#             "tradehold": 0,
#             "sticker_counter": 0,
#             "ss": 1,
#             "status": 2,
#             "created_at": "2026-01-16T16:21:25.403Z",
#             "bumped_at": "2026-04-09T22:07:46.000Z",
#             "name": "\u2605 Ursus Knife | Blue Steel (Minimal Wear)",
#             "class_id": "5437948172",
#             "skin_status": 1,
#             "discount": 22,
#             "suggested_price": 166590,
#             "category_id": 2,
#             "container_id": [
#                 1876,
#                 1487
#             ],
#             "exterior_id": 2,
#             "paint_id": 232,
#             "type_id": 1,
#             "typesub_id": 22,
#             "quality_id": 6,
#             "bot_steam_id": "76561198277289003"
#         },
#         {
#             "id": "6859299",
#             "asset_id": "49970450162",
#             "skin_id": 14204,
#             "bot_id": 741,
#             "price": 777770,
#             "float_id": "16916191338219174581",
#             "tradehold": 0,
#             "sticker_counter": 0,
#             "ss": -1,
#             "status": 2,
#             "created_at": "2026-02-27T16:28:03.099Z",
#             "bumped_at": "2026-04-09T17:48:08.000Z",
#             "name": "\u2605 StatTrak\u2122 Karambit | Crimson Web (Field-Tested)",
#             "class_id": "316826845",
#             "skin_status": 1,
#             "discount": 27,
#             "suggested_price": 1062000,
#             "category_id": 4,
#             "container_id": [
#                 7404,
#                 10133,
#                 4601,
#                 4003,
#                 4829,
#                 3071,
#                 793,
#                 251,
#                 647,
#                 119,
#                 112
#             ],
#             "exterior_id": 3,
#             "paint_id": 16,
#             "type_id": 1,
#             "typesub_id": 49,
#             "quality_id": 6,
#             "bot_steam_id": "76561198305881174"
#         },
# ]
# }