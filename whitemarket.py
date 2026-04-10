import requests
import json

# cookies = {
#     '_gcl_au': '1.1.5534641.1775820344',
#     '_ga': 'GA1.1.51222783.1775820344',
#     '_ga_H2DKJCFJ4N': 'GS2.1.s1775820344$o1$g1$t1775820451$j26$l0$h0',
#     '_ga_S12Y04446G': 'GS2.1.s1775820344$o1$g1$t1775820451$j25$l0$h0',
# }

headers = {
    'accept': '*/*',
    'accept-language': 'ru,ru-RU;q=0.9,en-US;q=0.8,en;q=0.7',
    'cache-control': 'no-cache',
    'content-type': 'application/json',
    'origin': 'https://white.market',
    'pragma': 'no-cache',
    'priority': 'u=1, i',
    'referer': 'https://white.market/',
    'sec-ch-ua': '"Chromium";v="146", "Not-A.Brand";v="24", "Google Chrome";v="146"',
    'sec-ch-ua-mobile': '?1',
    'sec-ch-ua-platform': '"Android"',
    'sec-fetch-dest': 'empty',
    'sec-fetch-mode': 'cors',
    'sec-fetch-site': 'same-site',
    'user-agent': 'Mozilla/5.0 (Linux; Android 6.0; Nexus 5 Build/MRA58N) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/146.0.0.0 Mobile Safari/537.36',
    'x-accept-language': 'en_US',
    # 'cookie': '_gcl_au=1.1.5534641.1775820344; _ga=GA1.1.51222783.1775820344; _ga_H2DKJCFJ4N=GS2.1.s1775820344$o1$g1$t1775820451$j26$l0$h0; _ga_S12Y04446G=GS2.1.s1775820344$o1$g1$t1775820451$j25$l0$h0',
}

json_data = {
    'query': '\n  query MarketList($search: MarketProductSearchInput, $forwardPagination: ForwardPaginationInput) {\n    market_list(search: $search, forwardPagination: $forwardPagination) {\n      totalCount\n      pageInfo {\n        hasNextPage\n        endCursor\n      }\n      edges {\n        node {\n          deliveryPromise\n          promo {\n            text\n            video\n            image\n            url\n          }\n          id\n          price {\n            value\n            currency\n          }\n          slug\n          similarQty\n          item {\n            ... on CSGOInventoryItem {\n              link\n              phaseEnum\n              float\n              stickers {\n                name\n                title\n                icon\n              }\n            }\n            isAdditionalDataMissed\n            appId\n            id\n            description {\n              steamPrice {\n                value\n                currency\n              }\n              description\n              icon(width: 90, height: 90)\n              iconLarge(width: 400, height: 300)\n              name\n              nameHash\n              isTradeable\n              ... on CSGOSteamItem {\n                isStatTrak\n                isSouvenir\n                charmImage\n                charmTitle\n                short\n                shortEn\n                skin\n                skinEn\n                rarity {\n                  value\n                  key\n                }\n                exterior {\n                  value\n                  key\n                }\n              }\n            }\n          }\n          offerType\n          isSuperDeal\n        }\n      }\n    }\n  }\n',
    'variables': {
        'search': {
            'sort': {
                'field': 'PRICE_ABS_DIFF',
                'type': 'ASC',
            },
            'distinctValues': True,
        },
        'forwardPagination': {
            'after': None,
            'first': 5,
        },
    },
    'operationName': 'MarketList',
}

response = requests.post('https://api.white.market/graphql/api', headers=headers, json=json_data)

print(json.dumps(response.json(), indent=4))


# RESPONSE
# {
#     "data": {
#         "market_list": {
#             "totalCount": 27716,
#             "pageInfo": {
#                 "hasNextPage": true,
#                 "endCursor": "YXJyYXljb25uZWN0aW9uOjQ="
#             },
#             "edges": [
#                 {
#                     "node": {
#                         "deliveryPromise": "MINUTES10",
#                         "promo": null,
#                         "id": "1f12cd3c-e40e-6400-9f5c-0242ac103002",
#                         "price": {
#                             "value": "592.71",
#                             "currency": "USD"
#                         },
#                         "slug": "esl-one-cologne-2014-nuke-souvenir-package-3574097053325313",
#                         "similarQty": 1,
#                         "item": {
#                             "link": null,
#                             "phaseEnum": null,
#                             "float": null,
#                             "stickers": [],
#                             "isAdditionalDataMissed": false,
#                             "appId": "730",
#                             "id": "1f12cd3c-da16-604c-9b92-0242ac103002",
#                             "description": {
#                                 "steamPrice": {
#                                     "value": "1791.71",
#                                     "currency": "USD"
#                                 },
#                                 "description": "This item commemorates the ESL One Cologne 2014 CS:GO Championship., Container Series #25 Contains one of the following: PP-Bizon | Irradiated Alert, MAG-7 | Irradiated Alert, Sawed-Off | Irradiated Alert, P90 | Fallout Warning, UMP-45 | Fallout Warning, XM1014 | Fallout Warning, M4A4 | Radiation Hazard, P250 | Nuclear Threat, Tec-9 | Nuclear Threat",
#                                 "icon": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJKz2lu_XsnXwtmkJjSU91dh8bjx-VW2FSLhjJnt8h1f6s2gfa9obqCVXzWUmbp057k8FijixRt1t2jRydqqIymebVRxXpt0FOYN4xm_wYH5d7S1vukvMDk/90fx90f",
#                                 "iconLarge": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJKz2lu_XsnXwtmkJjSU91dh8bjx-VW2FSLhjJnt8h1f6s2gfa9obqCVXzWUmbp057k8FijixRt1t2jRydqqIymebVRxXpt0FOYN4xm_wYH5d7S1vukvMDk/400fx300f",
#                                 "name": "ESL One Cologne 2014 Nuke Souvenir Package",
#                                 "nameHash": "ESL One Cologne 2014 Nuke Souvenir Package",
#                                 "isTradeable": true,
#                                 "isStatTrak": false,
#                                 "isSouvenir": true,
#                                 "charmImage": "",
#                                 "charmTitle": "",
#                                 "short": "ESL One Cologne 2014 Nuke Souvenir Package",
#                                 "shortEn": "ESL One Cologne 2014 Nuke Souvenir Package",
#                                 "skin": "ESL One Cologne 2014 Nuke Souvenir Package",
#                                 "skinEn": "ESL One Cologne 2014 Nuke Souvenir Package",
#                                 "rarity": {
#                                     "value": "Base Grade",
#                                     "key": "Rarity_Common"
#                                 },
#                                 "exterior": null
#                             }
#                         },
#                         "offerType": null,
#                         "isSuperDeal": false
#                     }
#                 },
#                 {
#                     "node": {
#                         "deliveryPromise": "MINUTES10",
#                         "promo": null,
#                         "id": "1f12ff4a-975a-6c36-b31f-b2cf80588db2",
#                         "price": {
#                             "value": "640.71",
#                             "currency": "USD"
#                         },
#                         "slug": "sticker-3dmax-katowice-2014-7928970837154148",
#                         "similarQty": 1,
#                         "item": {
#                             "link": "steam://run/730//+csgo_econ_action_preview%208B9B8B933282AB8BA388BB8FE98F838B9BBBE38BFB83F783C2BF",
#                             "phaseEnum": null,
#                             "float": null,
#                             "stickers": [],
#                             "isAdditionalDataMissed": false,
#                             "appId": "730",
#                             "id": "1f12ff4a-5836-6532-afc6-b2cf80588db2",
#                             "description": {
#                                 "steamPrice": {
#                                     "value": "1791.71",
#                                     "currency": "USD"
#                                 },
#                                 "description": "This item commemorates the The 2014 EMS One Katowice CS:GO Championship. This sticker can be applied to any weapon you own and can be scraped to look more worn. You can scrape the same sticker multiple times, making it a bit more worn each time, until it is removed from the weapon.",
#                                 "icon": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjM-sJnCW8Vli_YTxuAm2FVKimpvh5WxZuab6MfY1cPPKXj7JmegmtLZtGXyyxhlz6mrUztv7cSifPwUpXpR4W6dU5eKAn36h/90fx90f",
#                                 "iconLarge": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjM-sJnCW8Vli_YTxuAm2FVKimpvh5WxZuab6MfY1cPPKXj7JmegmtLZtGXyyxhlz6mrUztv7cSifPwUpXpR4W6dU5eKAn36h/400fx300f",
#                                 "name": "Sticker | 3DMAX | Katowice 2014",
#                                 "nameHash": "Sticker | 3DMAX | Katowice 2014",
#                                 "isTradeable": true,
#                                 "isStatTrak": false,
#                                 "isSouvenir": false,
#                                 "charmImage": "",
#                                 "charmTitle": "",
#                                 "short": "Sticker",
#                                 "shortEn": "Sticker",
#                                 "skin": "3DMAX | Katowice 2014",
#                                 "skinEn": "3DMAX | Katowice 2014",
#                                 "rarity": {
#                                     "value": "High Grade",
#                                     "key": "Rarity_Rare"
#                                 },
#                                 "exterior": null
#                             }
#                         },
#                         "offerType": null,
#                         "isSuperDeal": true
#                     }
#                 },
#                 {
#                     "node": {
#                         "deliveryPromise": "MINUTES10",
#                         "promo": null,
#                         "id": "1f13479e-2df2-672a-a658-0242ac103202",
#                         "price": {
#                             "value": "716.10",
#                             "currency": "USD"
#                         },
#                         "slug": "galil-ar-winter-forest-factory-new-5025096392036544",
#                         "similarQty": 2,
#                         "item": {
#                             "link": "steam://rungame/730/76561202255233023/+csgo_econ_action_preview%20S76561198446970204A50424493897D0",
#                             "phaseEnum": null,
#                             "float": "0.0644",
#                             "stickers": [
#                                 {
#                                     "name": "community2022_snow_glitter_6602",
#                                     "title": "Sticker | Snowfall (Glitter)",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMmuOHaC619h7dWkuAuoUhP-iann8StP-_e8Jqc8IajLDzSSlL0n4uA7G3uxxh8l4DmGzY78eC6TawBzA5R4Te4NtEOm0oqw3ckFmjo"
#                                 },
#                                 {
#                                     "name": "community2022_snow_glitter_6602",
#                                     "title": "Sticker | Snowfall (Glitter)",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMmuOHaC619h7dWkuAuoUhP-iann8StP-_e8Jqc8IajLDzSSlL0n4uA7G3uxxh8l4DmGzY78eC6TawBzA5R4Te4NtEOm0oqw3ckFmjo"
#                                 },
#                                 {
#                                     "name": "community2022_snow_glitter_6602",
#                                     "title": "Sticker | Snowfall (Glitter)",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMmuOHaC619h7dWkuAuoUhP-iann8StP-_e8Jqc8IajLDzSSlL0n4uA7G3uxxh8l4DmGzY78eC6TawBzA5R4Te4NtEOm0oqw3ckFmjo"
#                                 },
#                                 {
#                                     "name": "community2022_snow_glitter_6602",
#                                     "title": "Sticker | Snowfall (Glitter)",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMmuOHaC619h7dWkuAuoUhP-iann8StP-_e8Jqc8IajLDzSSlL0n4uA7G3uxxh8l4DmGzY78eC6TawBzA5R4Te4NtEOm0oqw3ckFmjo"
#                                 },
#                                 {
#                                     "name": "community2022_snow_glitter_6602",
#                                     "title": "Sticker | Snowfall (Glitter)",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMmuOHaC619h7dWkuAuoUhP-iann8StP-_e8Jqc8IajLDzSSlL0n4uA7G3uxxh8l4DmGzY78eC6TawBzA5R4Te4NtEOm0oqw3ckFmjo"
#                                 }
#                             ],
#                             "isAdditionalDataMissed": false,
#                             "appId": "730",
#                             "id": "1f13479e-1af1-650e-a1d2-0242ac103202",
#                             "description": {
#                                 "steamPrice": {
#                                     "value": "1725.00",
#                                     "currency": "USD"
#                                 },
#                                 "description": "A less expensive option among the terrorist-exclusive assault rifles, the Galil AR is a serviceable weapon in medium to long-range combat. It has been painted using a forest camouflage hydrographic.\n\nThe woods can be a dangerous place... never travel alone The Office Collection",
#                                 "icon": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGIGz3UqlXOLrxM-vMGmW8VNxu5Dx60noTyL2n5rp8SNJ0Pq3V6JiMvWAGliHyOBitfNWQyC0nQlp4m7Wy96geHvCPVQjA5d2ROYDtRC4lIGzYeLrtADejt0TzC6tj3tO7DErvbiqpszlmA/90fx90f",
#                                 "iconLarge": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGIGz3UqlXOLrxM-vMGmW8VNxu5Dx60noTyL2n5rp8SNJ0Pq3V6JiMvWAGliHyOBitfNWQyC0nQlp4m7Wy96geHvCPVQjA5d2ROYDtRC4lIGzYeLrtADejt0TzC6tj3tO7DErvbiqpszlmA/400fx300f",
#                                 "name": "Galil AR | Winter Forest",
#                                 "nameHash": "Galil AR | Winter Forest (Factory New)",
#                                 "isTradeable": true,
#                                 "isStatTrak": false,
#                                 "isSouvenir": false,
#                                 "charmImage": "",
#                                 "charmTitle": "",
#                                 "short": "Galil AR",
#                                 "shortEn": "Galil AR",
#                                 "skin": "Winter Forest",
#                                 "skinEn": "Winter Forest",
#                                 "rarity": {
#                                     "value": "Industrial Grade",
#                                     "key": "Rarity_Uncommon_Weapon"
#                                 },
#                                 "exterior": {
#                                     "value": "Factory New",
#                                     "key": "WearCategory0"
#                                 }
#                             }
#                         },
#                         "offerType": null,
#                         "isSuperDeal": false
#                     }
#                 },
#                 {
#                     "node": {
#                         "deliveryPromise": "MINUTES10",
#                         "promo": null,
#                         "id": "1f12cdb5-ff71-6a98-8d90-66bb190042e6",
#                         "price": {
#                             "value": "574.68",
#                             "currency": "USD"
#                         },
#                         "slug": "p250-modern-hunter-factory-new-3612125353806301",
#                         "similarQty": 3,
#                         "item": {
#                             "link": "steam://run/730//+csgo_econ_action_preview%20E2F21B7422495EE3FAC6C246E3CAE1D2E6DA3C5C4A0EE1A268E380E7EAE6F276C280EDEAE4F276C2DF926CE95FA7A2A1245980EDEAE7F276C2DFC288AC5EA7E27C86D980EDEAE1F276C2DFE2E2F355A77259145E8A61626262EE92E6D90E31D6",
#                             "phaseEnum": null,
#                             "float": "0.0674",
#                             "stickers": [
#                                 {
#                                     "name": "berlin2019_team_star_holo_4116",
#                                     "title": "Sticker | StarLadder (Holo) | Berlin 2019",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMikJ3ee6wQlpd67-U3mUyL5kZrvs3oI7ar7PKU4eaKRDz7GxL8ntrU4GSiyk0935mjWmNqoeSqSOA4lAsRuBbldQs0cuog"
#                                 },
#                                 {
#                                     "name": "berlin2019_team_star_holo_4116",
#                                     "title": "Sticker | StarLadder (Holo) | Berlin 2019",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMikJ3ee6wQlpd67-U3mUyL5kZrvs3oI7ar7PKU4eaKRDz7GxL8ntrU4GSiyk0935mjWmNqoeSqSOA4lAsRuBbldQs0cuog"
#                                 },
#                                 {
#                                     "name": "berlin2019_team_star_holo_4116",
#                                     "title": "Sticker | StarLadder (Holo) | Berlin 2019",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMikJ3ee6wQlpd67-U3mUyL5kZrvs3oI7ar7PKU4eaKRDz7GxL8ntrU4GSiyk0935mjWmNqoeSqSOA4lAsRuBbldQs0cuog"
#                                 },
#                                 {
#                                     "name": "berlin2019_team_star_holo_4116",
#                                     "title": "Sticker | StarLadder (Holo) | Berlin 2019",
#                                     "icon": "https://community.akamai.steamstatic.com/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGJai0ki7VeTHjMikJ3ee6wQlpd67-U3mUyL5kZrvs3oI7ar7PKU4eaKRDz7GxL8ntrU4GSiyk0935mjWmNqoeSqSOA4lAsRuBbldQs0cuog"
#                                 }
#                             ],
#                             "isAdditionalDataMissed": false,
#                             "appId": "730",
#                             "id": "1f12cdb5-a8bc-6bb2-9e2d-66bb190042e6",
#                             "description": {
#                                 "steamPrice": null,
#                                 "description": "A low-recoil firearm with a high rate of fire, the P250 is a relatively inexpensive choice against armored opponents. It has been painted using a photographic hunting camo hydrographic. The Militia Collection",
#                                 "icon": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGIGz3UqlXOLrxM-vMGmW8VNxu5Dx60noTyLhzMOwwipC0Pq7ZrBoMs-eAWOV0-BJvOhuRz39lkV-5zuEmN6seX-QbgYpA8B0QLZbtRXpmofgM-Pj4FSI3tkXxCj8hzQJsHhBKeBm5Q/90fx90f",
#                                 "iconLarge": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGIGz3UqlXOLrxM-vMGmW8VNxu5Dx60noTyLhzMOwwipC0Pq7ZrBoMs-eAWOV0-BJvOhuRz39lkV-5zuEmN6seX-QbgYpA8B0QLZbtRXpmofgM-Pj4FSI3tkXxCj8hzQJsHhBKeBm5Q/400fx300f",
#                                 "name": "P250 | Modern Hunter",
#                                 "nameHash": "P250 | Modern Hunter (Factory New)",
#                                 "isTradeable": true,
#                                 "isStatTrak": false,
#                                 "isSouvenir": false,
#                                 "charmImage": "",
#                                 "charmTitle": "",
#                                 "short": "P250",
#                                 "shortEn": "P250",
#                                 "skin": "Modern Hunter",
#                                 "skinEn": "Modern Hunter",
#                                 "rarity": {
#                                     "value": "Mil-Spec Grade",
#                                     "key": "Rarity_Rare_Weapon"
#                                 },
#                                 "exterior": {
#                                     "value": "Factory New",
#                                     "key": "WearCategory0"
#                                 }
#                             }
#                         },
#                         "offerType": null,
#                         "isSuperDeal": false
#                     }
#                 },
#                 {
#                     "node": {
#                         "deliveryPromise": "MINUTES10",
#                         "promo": null,
#                         "id": "1f1087db-6480-6632-9641-0242ac100002",
#                         "price": {
#                             "value": "1087.69",
#                             "currency": "USD"
#                         },
#                         "slug": "souvenir-desert-eagle-hand-cannon-well-worn-5763966219104098",
#                         "similarQty": 2,
#                         "item": {
#                             "link": "steam://rungame/730/76561202255233023/+csgo_econ_action_preview%20S76561198145085035A48835631429D10269544905620219433",
#                             "phaseEnum": null,
#                             "float": "0.4289",
#                             "stickers": [
#                                 {
#                                     "name": "eslkatowice2015_teamenvyus_gold_337",
#                                     "title": "Sticker | Team EnVyUs (Gold) | Katowice 2015",
#                                     "icon": "https://cdn.steamstatic.com/apps/730/icons/econ/stickers/eslkatowice2015/teamenvyus_gold.bd12538f7f17aa755d52c938fdb69da1c63acd55.png"
#                                 },
#                                 {
#                                     "name": "eslkatowice2015_esl_a_gold_301",
#                                     "title": "Sticker | ESL One (Gold) | Katowice 2015",
#                                     "icon": "https://cdn.steamstatic.com/apps/730/icons/econ/stickers/eslkatowice2015/esl_a_gold.edfc006ef6e5657b089cb8e6e0e80239e7851ec2.png"
#                                 },
#                                 {
#                                     "name": "eslkatowice2015_titan_gold_345",
#                                     "title": "Sticker | Titan (Gold) | Katowice 2015",
#                                     "icon": "https://cdn.steamstatic.com/apps/730/icons/econ/stickers/eslkatowice2015/titan_gold.7745590c7b21432d1748f57c64398cbfac444e72.png"
#                                 }
#                             ],
#                             "isAdditionalDataMissed": false,
#                             "appId": "730",
#                             "id": "1f1087db-6469-6388-8a2e-0242ac100002",
#                             "description": {
#                                 "steamPrice": {
#                                     "value": "2009.57",
#                                     "currency": "USD"
#                                 },
#                                 "description": "This item commemorates the 2015 ESL One Katowice CS:GO Championship. It was dropped during the Group Stage match between Team EnVyUs and Titan. As expensive as it is powerful, the Desert Eagle is an iconic pistol that is difficult to master but surprisingly accurate at long range. It has brass parts that have been given an acid patina inspired by antique brass cannons.\n\nBe prepared to encounter many thorns in the trials to come The Cobblestone Collection",
#                                 "icon": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGIGz3UqlXOLrxM-vMGmW8VNxu5Dx60noTyL1m5fn8Sdk7uORYKVjJPOSAGmfz9F7teVgWiT9xkRx52iEmNaucCifbgNxWcB5Q-RetBG9lICzYry37lSMiN4QmCmv3DQJsHjd12qg6g/90fx90f",
#                                 "iconLarge": "https://steamcommunity-a.akamaihd.net/economy/image/i0CoZ81Ui0m-9KwlBY1L_18myuGuq1wfhWSaZgMttyVfPaERSR0Wqmu7LAocGIGz3UqlXOLrxM-vMGmW8VNxu5Dx60noTyL1m5fn8Sdk7uORYKVjJPOSAGmfz9F7teVgWiT9xkRx52iEmNaucCifbgNxWcB5Q-RetBG9lICzYry37lSMiN4QmCmv3DQJsHjd12qg6g/400fx300f",
#                                 "name": "Souvenir Desert Eagle | Hand Cannon",
#                                 "nameHash": "Souvenir Desert Eagle | Hand Cannon (Well-Worn)",
#                                 "isTradeable": true,
#                                 "isStatTrak": false,
#                                 "isSouvenir": true,
#                                 "charmImage": "",
#                                 "charmTitle": "",
#                                 "short": "Souvenir Desert Eagle",
#                                 "shortEn": "Souvenir Desert Eagle",
#                                 "skin": "Hand Cannon",
#                                 "skinEn": "Hand Cannon",
#                                 "rarity": {
#                                     "value": "Restricted",
#                                     "key": "Rarity_Mythical_Weapon"
#                                 },
#                                 "exterior": {
#                                     "value": "Well-Worn",
#                                     "key": "WearCategory3"
#                                 }
#                             }
#                         },
#                         "offerType": null,
#                         "isSuperDeal": false
#                     }
#                 }
#             ]
#         }
#     }
# }
