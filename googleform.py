import datetime
import threading
import json
import re
import time
import requests
import os
import csv
import random
from collections import OrderedDict
from bs4 import BeautifulSoup
from discord_webhook import DiscordEmbed,DiscordWebhook
from selenium import webdriver
import logging
from selenium.webdriver.chrome.service import Service

from utilities.captcha import Captcha
from utilities.logger import Logger
from utilities.proxy import ProxyManager
from utilities.session import Session
from utilities.webhook import Webhook

import utilities.constants as constants
import utilities.utils as utils

MODULE_NAME = "GoogleForm"

class Scraper(object):
    def __init__(self, task, task_id):
        self.task = task

        self.logger = Logger(MODULE_NAME, task_id, account=False)
        self.session = Session().create_session(platform="chrome")
        self.webhook = Webhook(utils.get_webhook_url())
        self.captcha = Captcha(self.logger, utils.get_error_delay())

        if self.task["Proxies"].proxies:
            self.session.proxies = self.task["Proxies"].random_proxy()
        
        self.scrape()
        self.create_csv_file()
                                     
    def rotate_proxy(self):
        if self.task["Proxies"].proxies:
            self.session.proxies.update(self.task["Proxies"].random_proxy())
    
    def sleep(self):
        time.sleep(int(utils.get_error_delay()))
    
    def identify_field(self, number):
        if number == 0:
            return "SMALL_TEXT"
        elif number == 1:
            return "LARGE_TEXT"
        elif number == 2:
            return "MULTIPLE_CHOICE"
        elif number == 3:
            return "DROPDOWN"
        elif number == 4:
            return "CHECKBOX"
        elif number == 6:
            return "TEXT"
        elif number == 8:
            return "NEW_PAGE"
        elif number == 9:
            return "DATE"
        elif number == 11:
            return "IMAGE"
        else:
            return "Unsupported"
    
    def scrape(self):
        self.logger.pending("Scraping Google Form...")

        headers = OrderedDict([
            ("upgrade-insecure-requests", "1"),
            ("user-agent", constants.USER_AGENT),
            ("accept", "text/html,application/xhtml+xml,application/xml;q=0.9,image/avif,image/webp,image/apng,*/*;q=0.8,application/signed-exchange;v=b3;q=0.7"),
            ("sec-fetch-site", "none"),
            ("sec-fetch-mode", "navigate"),
            ("sec-fetch-user", "?1"),
            ("sec-fetch-dest", "document"),
            ("sec-ch-ua", constants.SEC_CH_UA),
            ("sec-ch-ua-mobile", "?0"),
            ("sec-ch-ua-platform", '"Windows"'),
            ("accept-encoding", "gzip, deflate, br"),
            ("accept-language", "en-US,en;q=0.9")
        ])

        while True:
            try:
                response = self.session.get(
                    self.task["Product"],
                    headers=headers,
                    timeout=20
                )
            except:
                self.logger.error("Error Scraping Google Form - Request Error")
                self.rotate_proxy()
                continue
            
            if response.status_code == 200:
                try:
                    parsed = json.loads(re.search("var FB_PUBLIC_LOAD_DATA_ = (.+?)</script>", response.text).group(1)[:-1])

                    self.googleform_name = parsed[1][8].replace(" ", "_").replace('"', "_").replace(".", "_").replace("'", "").replace('"', "_").replace("*", "_").replace("'", "_").replace("#", "_").replace("`", "_")

                    if '<input type="email"' in response.text:
                        self.email = True
                    else:
                        self.email = False

                    self.fields = []
                    for field in parsed[1][1]:
                        data = {
                            "type": self.identify_field(field[3]),
                            "value": f"entry.{field[0]}",
                            "name": str(field[1]).replace(",", "")
                        }

                        if data["type"] in ["MULTIPLE_CHOICE", "DROPDOWN", "CHECKBOX"]:     
                            data["choices"] = field[4][0][1]
                        
                        self.fields.append(data)

                    if self.email:
                        data = {
                            "type": "TEXT",
                            "value": None,
                            "name": "Email"
                        }

                        self.fields.insert(0, data)
                    
                    self.logger.success("Succesfully Scraped Google Form")

                    return True
                except:
                    self.logger.error("Error Scraping Google Form, retrying")
                    self.sleep()
                    continue
            
            elif response.status_code == 403:
                self.logger.error("Error Scraping Google Form - Access Denied [403]")
                self.rotate_proxy()
                continue

            elif response.status_code == 404:
                self.logger.error("Error Scraping Google Form - Page Not Found [404]")
                self.sleep()
                continue

            elif response.status_code == 429:
                self.logger.error("Error Scraping Google Form - Rate Limited [429]")
                self.rotate_proxy()
                continue

            else:
                self.logger.error(f"Error Scraping Google Form - Site Error [{response.status_code}]")
                self.sleep()
                continue
    
    def create_csv_file(self):
        if not os.path.isdir(f"{utils.create_main_directory()}/Tasks/Googleform/{self.googleform_name}.csv"):
            with open(f"{utils.create_main_directory()}/Tasks/Googleform/{self.googleform_name}.csv", "w", newline="") as csv_file:
                writer = csv.writer(csv_file)
                
                header = ["Product", "Mode"]
                for field in self.fields:
                    if field["type"] != "NEW_PAGE":
                        header.append(field["name"])

                writer.writerow(header)

                self.send_webhook_info()
        else:
            self.logger.error(f"Google Form Already Scraped [{self.googleform_name}.csv]")

            return True
    
    def send_webhook_info(self):
        webhook = DiscordWebhook(url=utils.get_webhook_url())
        embed = DiscordEmbed(title="Succesfully Scraped Google Form", color="191970")
        embed.set_author(name=constants.DOMAINS[MODULE_NAME])

        for field in self.fields:
            if field.get("choices") is not None:
                choices = []
                for arrays in field["choices"]:
                    for array in arrays:
                        if array is not None:
                            if not isinstance(array, int):
                                choices.append(array)
                
                choices = "\n".join(choices)
                embed.add_embed_field(name=field["name"], value=f"**Type:** {field['type']}, \n**Choices:** \n{choices}", inline=False)
            
            else:
                embed.add_embed_field(name=field["name"], value=f"**Type:** {field['type']}", inline=False)
            
        embed.set_footer(text=f"{constants.BOT_NAME} {constants.BOT_VERSION}", icon_url=constants.BOT_IMAGE)
        embed.set_timestamp()

        webhook.add_embed(embed)
        webhook.execute()
    
class Module(object):
    def __init__(self, task, task_id):
        self.task = task

        self.logger = Logger(MODULE_NAME, task_id, account=False)
        self.session = Session().create_session(platform="chrome")
        self.webhook = Webhook(utils.get_webhook_url())
        self.captcha = Captcha(self.logger, utils.get_error_delay()) 

        self.set_session()   
        self.prepare()
        self.submit_to_api()
        self.submit_form()

    def sleep(self):
        time.sleep(int(utils.get_error_delay()))
    
    def identify_field(self, number):
        if number == 0:
            return "SMALL_TEXT"
        elif number == 1:
            return "LARGE_TEXT"
        elif number == 2:
            return "MULTIPLE_CHOICE"
        elif number == 3:
            return "DROPDOWN"
        elif number == 4:
            return "CHECKBOX"
        elif number == 6:
            return "TEXT"
        elif number == 8:
            return "NEW_PAGE"
        elif number == 9:
            return "DATE"
        elif number == 11:
            return "IMAGE"
        else:
            return "Unsupported"
    
    def set_session(self):
        options = webdriver.ChromeOptions()
        
        options.add_experimental_option('excludeSwitches', ['enable-logging'])
        options.add_argument('--ignore-certificate-errors')

        self.driver = webdriver.Chrome(executable_path=utils.get_chromedriver_path(), options=options)
    
    def submit_to_api(self):
        self.id = utils.generate_id()

        document = {
            "id": self.id,
            "data": {
                "url": self.post_url,
                "fields": self.data
            }
        }

        try:
            response = self.session.post(
                "", #fill with your own API endpoint
                json=document,
                timeout=20
            )
        except:
            self.logger.error("Error Submitting To API, retrying")
            self.rotate_proxy()
        
        if response.status_code == 200:
            return True
    
    def prepare(self):
        self.logger.pending("Preparing Raffle Entry...")
    
        while True:
            try:
                response = self.driver.get(self.task["Product"])
            except:
                self.logger.error("Error Preparing Raffle Entry - Request Error")
                self.rotate_proxy()
                continue
            
            try:
                scraper = BeautifulSoup(self.driver.page_source, "html.parser")

                self.fbzx = ["fbzx", scraper.find("input", {"name": "fbzx"})["value"]]
                self.page_history = ["pageHistory", scraper.find("input", {"name": "pageHistory"})["value"]]
                self.fvv = ["fvv", scraper.find("input", {"name": "fvv"})["value"]]
                self.partial_response = ["partialResponse", scraper.find("input", {"name": "partialResponse"})["value"].replace("&quot;", '"')]
                self.post_url = re.findall(r'<form action="(.*?)" target="_self" method="POST', self.driver.page_source)[0]

                parsed = json.loads(re.search("var FB_PUBLIC_LOAD_DATA_ = (.+?)</script>", self.driver.page_source).group(1)[:-1])

                if '<input type="email"' in self.driver.page_source:
                    self.email = True
                    self.senitel = True
                else:
                    self.email = False
                    self.senitel = False

                self.fields = []
                for field in parsed[1][1]:
                    data = {
                        "type": self.identify_field(field[3]),
                        "value": f"entry.{field[4][0][0]}",
                        "name": str(field[1]).replace(",", "")
                    }

                    if data["type"] in ["MULTIPLE_CHOICE", "DROPDOWN", "CHECKBOX"]:
                        data["choices"] = field[4][0][1]
                        
                    self.fields.append(data)
                
                self.data = []
                for field in self.fields:
                    for key, value in self.task.items():
                        if field["name"].strip() in key.strip():
                            self.data.append([field["value"], value])
                    
                self.data.append(self.fbzx)
                self.data.append(self.page_history)
                self.data.append(self.fvv)
                self.data.append(self.partial_response)

                if self.email:
                    self.data.append(["emailAddress", self.task["Email"]])
                
                if self.senitel:
                    number = re.findall(r'<input type="hidden" name="entry.(.*?)_sentinel"', self.driver.page_source)[0]
                    self.data.append([f"entry.{number}_sentinel", ""])

                self.logger.success("Succesfully Prepared Raffle Entry")

                return True
            except:
                self.logger.error("Error Preparing Raffle Entry, retrying")
                self.sleep()
                continue
    
    def submit_form(self):
        self.logger.pending("Entering Raffle...")
        try:
            response = self.driver.get(
                f"?id={self.id}" # fill with your own API endpoint
            )
        except:
            self.logger.error("Error Entering Raffle, retrying")
            self.sleep()

        if "/formResponse" in self.driver.current_url:
            self.driver.quit()
            self.logger.success("Succesfully Entered Raffle")

            data = {
                "site url": constants.DOMAINS[MODULE_NAME],
                "product name": self.task["Product"],
                "product size": "None",
                "email": "None",
                "proxy list": self.task["Proxy List"],
                "profile": "None",
                "product image": constants.BOT_IMAGE
            }

            self.webhook.entry("success", data)

            return True
        else:
            self.logger.error("Error Entering Raffle, retrying")
            self.driver.quit()
            self.sleep()

class MultiplePages(object):
    def __init__(self, task, task_id):
        self.task = task

        self.logger = Logger(MODULE_NAME, task_id, account=False)
        self.session = Session().create_session(platform="chrome")
        self.webhook = Webhook(utils.get_webhook_url())
        self.captcha = Captcha(self.logger, utils.get_error_delay()) 

        self.pages = 0
        self.submitted = []

        self.set_session()   
        self.prepare()
        self.handle_form()
    
    def sleep(self):
        time.sleep(int(utils.get_error_delay()))
    
    def identify_field(self, number):
        if number == 0:
            return "SMALL_TEXT"
        elif number == 1:
            return "LARGE_TEXT"
        elif number == 2:
            return "MULTIPLE_CHOICE"
        elif number == 3:
            return "DROPDOWN"
        elif number == 4:
            return "CHECKBOX"
        elif number == 6:
            return "TEXT"
        elif number == 8:
            return "NEW_PAGE"
        elif number == 9:
            return "DATE"
        elif number == 11:
            return "IMAGE"
        else:
            return "Unsupported"
    
    def set_session(self):
        options = webdriver.ChromeOptions()
        
        options.add_experimental_option('excludeSwitches', ['enable-logging'])
        options.add_argument('--ignore-certificate-errors')

        service = Service(executable_path=utils.get_chromedriver_path())

        self.driver = webdriver.Chrome(service=service, options=options)
    
    def prepare(self):
        self.logger.pending("Preparing Raffle Entry...")
    
        while True:
            try:
                response = self.driver.get(self.task["Product"])
            except:
                self.logger.error("Error Preparing Raffle Entry - Request Error")
                self.rotate_proxy()
                continue
            
            try:
                scraper = BeautifulSoup(self.driver.page_source, "html.parser")

                self.fbzx = ["fbzx", scraper.find("input", {"name": "fbzx"})["value"]]
                self.fvv = ["fvv", scraper.find("input", {"name": "fvv"})["value"]]
                self.partial_response = ["partialResponse", scraper.find("input", {"name": "partialResponse"})["value"].replace("&quot;", '"')]
                self.post_url = re.findall(r'<form action="(.*?)" target="_self" method="POST', self.driver.page_source)[0]

                parsed = json.loads(re.search("var FB_PUBLIC_LOAD_DATA_ = (.+?)</script>", self.driver.page_source).group(1)[:-1])

                if '<input type="email"' in self.driver.page_source:
                    self.email = True
                    self.senitel = True
                
                else:
                    self.email = False
                    self.senitel = False

                self.fields = []
                for field in parsed[1][1]:
                    field_type = self.identify_field(field[3])

                    if field_type in ["NEW_PAGE"]:
                        value = None
                    else:
                        value = f"entry.{field[4][0][0]}"

                    data = {
                        "type": field_type,
                        "value": value,
                        "name": str(field[1]).replace(",", "")
                    }

                    if data["type"] in ["MULTIPLE_CHOICE", "DROPDOWN", "CHECKBOX"]:
                        data["choices"] = field[4][0][1]
                        
                    self.fields.append(data)

                self.data = []
                for field in self.fields:
                    for key, value in self.task.items():
                        if field["name"].strip() in key.strip():
                            self.data.append([field["value"], value, field["type"]])

                if self.email:
                    self.data.insert(0, ["emailAddress", self.task["Email"]])
                
                if self.senitel:
                    self.number = re.findall(r'<input type="hidden" name="entry.(.*?)_sentinel"', self.driver.page_source)[0]
                
                self.logger.success("Succesfully Prepared Raffle Entry")

                return True
            except:
                self.logger.error("Error Preparing Raffle Entry, retrying")
                self.sleep()
                continue
    
    def split_pages(self, liste):
        self.result = []
        sublist = []

        for item in liste:
            if item[2] == "NEW_PAGE":
                if sublist:  
                    self.result.append(sublist)
                    sublist = [] 
            else:
                sublist.append(item)

        if sublist:  
            self.result.append(sublist)

        return self.result
    
    def build_partial(self):
        if len(self.submitted) == 0:
            return [None, None, self.fbzx[1]]
        else:
            index = [
                [],
                None,
                self.fbzx[1]
            ]
        
            for item in self.submitted:
                answer = [
                    None,
                    item[0].split(".")[1],
                    [
                        item[1]
                    ]
                ]

                index[0].append(answer)
        
        return index
    
    def submit_to_api(self, data):
        url_id = utils.generate_id()

        document = {
            "id": url_id,
            "data": {
                "url": self.post_url,
                "fields": data
            }
        }

        try:
            response = self.session.post(
                "", # fill with your own API endpoint
                json=document,
                timeout=20
            )
        except:
            self.logger.error("Error Submitting To API, retrying")
            self.rotate_proxy()
        
        if response.status_code == 200:
            return url_id
    
    def build_pages(self):
        if self.pages == 0:
            return "0"
        elif self.pages == 1:
            return "0,1"
        elif self.pages == 2:
            return "0,1,2"
        elif self.pages == 3:
            return "0,1,2,3"
        elif self.pages == 4:
            return "0,1,2,3,4"
        elif self.pages == 5:
            return "0,1,2,3,4,5"
        elif self.pages == 6:
            return "0,1,2,3,4,5,6"
        else:
            raise Exception("Contact Devs if you need more pages")    

    def handle_pages(self):
        self.urls = []
        start = 1
        split_pages = self.split_pages(self.data)
        for pages in split_pages:
            partialResponse = self.build_partial()

            for page in pages:
                self.submitted.append(page)

            pages.append(self.fbzx)
            pages.append(self.fvv)

            pages.append(["partialResponse", partialResponse])

            if len(split_pages) != start:
                pages.append(["continue", "1"])

            pages.append(["pageHistory", self.build_pages()])

            if self.senitel:
                pages.append([f"entry.{self.number}_sentinel", ""])

            self.pages += 1
            start += 1
            
            self.urls.append(self.submit_to_api(pages))
    
        return self.urls
    
    def submit_form(self, id):
        self.logger.pending("Entering Raffle...")
        try:
            response = self.driver.get(
                f"?id={id}" # fill with your own API endpoint
            )
        except:
            self.logger.error("Error Entering Raffle, retrying")
            self.sleep()

        if "viewform?usp=form_confirm" in self.driver.page_source and "formResponse" in self.driver.current_url:
            self.driver.quit()
            self.logger.success("Succesfully Entered Raffle")

            data = {
                "site url": constants.DOMAINS[MODULE_NAME],
                "product name": self.task["Product"],
                "product size": "None",
                "email": "None",
                "proxy list": self.task["Proxy List"],
                "profile": "None",
                "product image": constants.BOT_IMAGE
            }

            self.webhook.entry("success", data)

            return True
        
        elif "formResponse" in self.driver.current_url:
            return True

        else:
            self.logger.error("Error Entering Raffle, retrying")
            self.driver.quit()
            self.sleep()
    
    def handle_form(self):
        self.logger.pending("Entering Raffle...")
        for url in self.handle_pages():
            time.sleep(1.5)
            self.submit_form(url)
        
        return True
