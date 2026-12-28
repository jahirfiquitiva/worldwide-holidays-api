import re
import datetime
import holidays
import pycountry
import traceback
from countryinfo import CountryInfo
from flask import Flask, make_response, request, jsonify

regex = re.compile(re.escape("(Observed)"), re.IGNORECASE)

app = Flask("Holidays API")

countries = list(pycountry.countries)
countries_dict = {country.alpha_2: country for country in countries}
countries_langs_dict = {country.alpha_2: CountryInfo(country.alpha_2).languages() for country in countries}

country_to_lang = {
    'ES': 'es',  # Spain
    'US': 'en_US',  # United States
    'PL': 'pl',  # Poland
}


def get_current_year():
    now = datetime.datetime.now()
    date = now.date()
    year = date.strftime("%Y")
    return int(year)


def remove_spaces(string):
    return string.replace(" ", "")


def remove_duplicated_holidays(holidays_list: list, country: str):
    unique_holidays = {}
    new_array = []

    for holiday in holidays_list:
        holiday_name = holiday['name']
        holiday_date = holiday['date']
        key = (holiday_name, holiday_date)  # Create a unique key based on name and date

        if key not in unique_holidays:
            unique_holidays[key] = holiday  # Store the holiday if it's unique

    for holiday in unique_holidays.values():
        holiday_name = holiday['name']
        holiday_date = holiday['date']

        # Check if there are multiple holidays with the same name
        holiday_options = [h for h in holidays_list if h['name'] == holiday_name and h['date'] == holiday['date']]

        if len(holiday_options) == 1:
            new_array.append(holiday_options[0])
        else:
            try:
                observed_option = [d for d in holiday_options if d['observed']]
                not_observed_option = [d for d in holiday_options if not d['observed']]

                if country == "MX":
                    if holiday_name in ["Año Nuevo", "Día de la Independencia"]:
                        # Choose the not observed option for specific holidays
                        new_array.append(not_observed_option[0] if not_observed_option else observed_option[0])
                    else:
                        new_array.append(observed_option[0] if observed_option else not_observed_option[0])
                else:
                    # Default behavior for other countries
                    new_array.append(observed_option[0] if observed_option else not_observed_option[0])
            except IndexError:
                print(f"No valid options for holiday: {holiday_name} on {holiday_date}")

    return new_array

def pick_localized(languages, officials):
    languages = languages or []
    result = []

    # first-appearance en_ entry, independent of officials matching
    en_entry = next((l for l in languages if l.startswith("en")), None)

    for o in officials:
        if o == "en":
            continue  # handled separately above
        matches = [l for l in languages if l.startswith(o)]
        non_us = [l for l in matches if l != f"{o}_US"]
        chosen = non_us[0] if non_us else (matches[0] if matches else None)
        if chosen is not None:
            result.append(chosen)

    if en_entry is not None:
        result.insert(0, en_entry)

    return result

def get_country_holidays(country: str, year: int = None, upcoming: bool = False):
    try:
        supported = holidays.list_localized_countries()
        supported_langs = supported.get(remove_spaces(country))
        # print("Country:", country, "- Supported languages:", supported_langs)
        country_langs = countries_langs_dict["GB" if country == "UK" else country]
        # print("Country:", country, "- Official languages:", country_langs)
        valid_langs = pick_localized(supported_langs, country_langs)
        # print("Country:", country, "- Valid languages:", valid_langs)
        main_lang = valid_langs.pop(0) if len(valid_langs) > 0 else None
        alt_langs = [item for item in valid_langs if
                     (item != "en_US" and country != "US") and item != main_lang] if valid_langs is not None else []
        # print("Country:", country, "- Alternative languages:", alt_langs)
        all_holidays = holidays.country_holidays(country=remove_spaces(country), years=year, language=main_lang).items()
        localized_holidays = []
        if len(alt_langs) > 0:
            all_localized_holidays = holidays.country_holidays(country=remove_spaces(country), years=year,
                                                               language=country_to_lang.get(country.upper(),
                                                                                            alt_langs[0])).items()
            if all_localized_holidays is not None:
                localized_holidays = list(sorted(all_localized_holidays))
        # Get the current date
        current_date = datetime.date.today()
        clean_holidays = []
        for index, (date, name) in enumerate(sorted(all_holidays)):
            if upcoming and date < current_date:
                continue
            clean_name = name.split(";")[0]
            names = str(regex.sub("", clean_name)).strip().split("[")
            default_name = names[0].strip()
            if len(localized_holidays) > 0:
                d, localized_name = localized_holidays[index]
                clean_localized_name_strings = localized_name.split(';')
                clean_name = clean_localized_name_strings[0].split('(')[0].strip()
            clean_holidays.append({
                "date": date.isoformat(),
                "name": clean_name.split('(')[0].strip(),
                "altName": default_name.split('(')[0].strip(),
                "originalName": " ".join(
                    [clean_name, f"[{default_name}]" if clean_name != default_name else "",
                     "(Observed)" if "observed" in name.lower() else ""]).strip(),
                "observed": "observed" in name.lower(),
            })
        return remove_duplicated_holidays(clean_holidays, country)
    except Exception as e:
        print(e)
        traceback.print_exc()
        return None


def get_supported_countries():
    try:
        supported_countries_and_subdivisions = holidays.list_supported_countries(True)
        supported_countries = []
        for country_code in supported_countries_and_subdivisions:
            supported_countries.append(country_code)
        return supported_countries
    except Exception as e:
        print(e)
        return []


@app.route('/')
def hello_world():  # put application's code here
    return 'Hello World!'


@app.route('/holidays', methods=['GET'])
def get_holidays():
    country = str(request.args.get('country', default='', type=str)).upper()
    year = request.args.get('year', default=get_current_year(), type=int)
    upcoming = request.args.get('upcoming', default="false", type=str).lower() == "true"
    if len(country) <= 0:
        return make_response(jsonify(error="No country or country code provided"), 400)
    country_holidays = get_country_holidays(country, year, upcoming)
    # An empty list is a valid answer, like upcoming holidays in the last days of December
    if country_holidays is None:
        error = "No holidays found for country or country code: \"" + country + "\". Try with ISO code. This code is case-sensitive"
        return make_response(jsonify(error=error), 404)
    try:
        country_obj = countries_dict["GB" if country == "UK" else country]
        country_data = {
            'name': country_obj.name,
            'officialName': country_obj.official_name if hasattr(country, 'official_name') else None,
            'flag': country_obj.flag,
            'alpha2': country_obj.alpha_2,
        }
        return make_response(
            jsonify(holidays=country_holidays, count=len(country_holidays), country=country_data), 200)
    except Exception as e:
        print(e)
        error = "No holidays found for country or country code: \"" + country + "\". Try with ISO code. This code is case-sensitive"
        return make_response(jsonify(error=error), 404)


@app.route('/countries', methods=['GET'])
def get_countries():
    supported_countries = get_supported_countries()
    if len(supported_countries) <= 0:
        return make_response(jsonify(error="No countries supported"), 404)
    countries_data = [
        {
            'alpha2': country.alpha_2,
            'flag': country.flag,
            'name': country.name,
            'officialName': country.official_name if hasattr(country, 'official_name') else None,
        }
        for code in supported_countries if (country := countries_dict.get(code)) is not None
    ]
    return make_response(
        jsonify(
            countries=sorted(supported_countries),
            count=len(supported_countries),
            countriesData={country['alpha2']: country for country in countries_data}),
        200)


if __name__ == "__main__":
    # hoster = socket.gethostbyname(socket.gethostname())
    # app.run(host=hoster)
    app.run()
