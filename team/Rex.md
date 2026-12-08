# TODO

set up database in a way where columns adapt to the dataset entered - includes automatically assigning a column as numeric

change missing values to 0 instead of dropping if they are numerical, otherwise drop them

show graphs grouped by food type which include revenue or profit and find most profitable items and graph an items popularity over time and net profit over time maybe revenue/cost over time for efficiency

update caching after we figure out what endpoints will be

implement data processing into main.py

# Potential features

exporting a cleaned up verison of the csv that only has key data or presents data differently


# more in depth:

in main.py:

/upload has to be the first thing done, it initializes the databse otherwise the database is empty * maybe the database can be initialized earlier on a blank dataset and it gets rewritten with the new one?

solution - initialize an empty dataset at th