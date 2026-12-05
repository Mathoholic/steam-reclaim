from steamreclaim.vdf import parse


def test_parse_nested_vdf():
    text = '''
    "libraryfolders"
    {
        "0"
        {
            "path"        "/games/Steam"
            "apps"
            {
                "570"        "1"
            }
        }
    }
    '''
    data = parse(text)
    assert data["libraryfolders"]["0"]["path"] == "/games/Steam"
    assert data["libraryfolders"]["0"]["apps"]["570"] == "1"


def test_parse_appmanifest():
    text = '''
    "AppState"
    {
        "appid"        "570"
        "name"        "Dota 2"
    }
    '''
    data = parse(text)
    assert data["AppState"]["appid"] == "570"
    assert data["AppState"]["name"] == "Dota 2"
