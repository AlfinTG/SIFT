# UCI SMS Spam Collection v.1

- Source: https://archive.ics.uci.edu/dataset/228/sms+spam+collection
- Download URL: https://archive.ics.uci.edu/static/public/228/sms+spam+collection.zip
- File: `SMSSpamCollection` (5,574 rows: 4,827 ham, 747 spam), tab-separated `label<TAB>text`
- UCI readme: `UCI_README.txt`

Citation: Almeida, T.A., Gómez Hidalgo, J.M., Yamakami, A. (2011). "Contributions to the Study of SMS Spam Filtering: New Collection and Results." Proceedings of the 2011 ACM Symposium on Document Engineering (ACM DOCENG'11).

The files are committed here so training is reproducible offline (`python -m ml.train_public_sms`). `python -m ml.download_sms_spam` re-downloads the archive if the data file is missing.
