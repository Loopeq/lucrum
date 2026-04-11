import requests
import json 

url = "https://api.uuskins.com/api/vertex/commodity/query/spu/list"

headers = {
    "accept": "application/json, text/plain, */*",
    "accept-language": "ru,ru-RU;q=0.9,en-US;q=0.8,en;q=0.7",
    "cache-control": "no-cache",
    "content-type": "application/json",
    "origin": "https://www.uuskins.com",
    "pragma": "no-cache",
    "priority": "u=1, i",
    "referer": "https://www.uuskins.com/",
    "sec-ch-ua": '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
    "sec-ch-ua-mobile": "?1",
    "sec-ch-ua-platform": '"Android"',
    "sec-fetch-dest": "empty",
    "sec-fetch-mode": "cors",
    "sec-fetch-site": "same-site",
    "user-agent": "Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Mobile Safari/537.36",
}

payload = {
    "categoryId": 4858,
    "pageIndex": 1,
    "pageSize": 5,
    "keyword": "",
    "businessType": 1,
    "language": "en",
    "appId": "730",
    # "requestId": "j0LNziW2Q2lNfH2nuxAwHg==",
}

response = requests.post(url, headers=headers, json=payload)

print("Status:", response.status_code)
print(json.dumps(response.json(), indent=4))

# RESPONSE
# Status: 200
# {
#     "code": 0,
#     "msg": "success",
#     "timestamp": "1775814495173",
#     "data": {
#         "items": [
#             {
#                 "id": "109638",
#                 "name": "Charm | Lil' SAS",
#                 "imgUrl": "https://pic.uuskins.com/csgo/template/c7c2ddb81d3b4b398d100b1f8299a35b.png",
#                 "minPrice": "0.36",
#                 "hashName": "Charm | Lil' SAS",
#                 "steamReferencePrice": "0.56",
#                 "rarityColor": "4B69FF",
#                 "rentMinPrice": "0",
#                 "pointMinPrice": "0.36",
#                 "minPoint": 360
#             },
#             {
#                 "id": "109524",
#                 "name": "Charm | Lil' Ava",
#                 "imgUrl": "https://pic.uuskins.com/csgo/template/8c54e6974bd643fc81329d76785b0d30.png",
#                 "minPrice": "0.15",
#                 "hashName": "Charm | Lil' Ava",
#                 "steamReferencePrice": "0.22",
#                 "rarityColor": "4B69FF",
#                 "rentMinPrice": "0",
#                 "pointMinPrice": "0",
#                 "minPoint": 0
#             },
#             {
#                 "id": "109577",
#                 "name": "Charm | Baby's AK",
#                 "imgUrl": "https://pic.uuskins.com/csgo/template/52b97ba72ed14305b7914b6ac5f22879.png",
#                 "minPrice": "0.28",
#                 "hashName": "Charm | Baby's AK",
#                 "steamReferencePrice": "0.4",
#                 "rarityColor": "4B69FF",
#                 "rentMinPrice": "0",
#                 "pointMinPrice": "0.3",
#                 "minPoint": 300
#             },
#             {
#                 "id": "109666",
#                 "name": "Charm | Die-cast AK",
#                 "imgUrl": "https://pic.uuskins.com/csgo/template/e351765556344544beb6ea7c2b2526be.png",
#                 "minPrice": "5.23",
#                 "hashName": "Charm | Die-cast AK",
#                 "steamReferencePrice": "7.23",
#                 "rarityColor": "8847FF",
#                 "rentMinPrice": "0",
#                 "pointMinPrice": "5.23",
#                 "minPoint": 5230
#             },
#             {
#                 "id": "109703",
#                 "name": "Charm | Chicken Lil'",
#                 "imgUrl": "https://pic.uuskins.com/csgo/template/280cfb22061545b7a0ec2b5f611fc401.png",
#                 "minPrice": "1.44",
#                 "hashName": "Charm | Chicken Lil'",
#                 "steamReferencePrice": "1.99",
#                 "rarityColor": "8847FF",
#                 "rentMinPrice": "0",
#                 "pointMinPrice": "1.44",
#                 "minPoint": 1440
#             }
#         ]
#     }
# }
