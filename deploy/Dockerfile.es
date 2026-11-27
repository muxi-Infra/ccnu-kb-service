FROM docker.elastic.co/elasticsearch/elasticsearch:8.15.3

# 中文分词：IK（支持自定义词典，便于后续补华师专有名词）
RUN bin/elasticsearch-plugin install --batch \
    https://get.infini.cloud/elasticsearch/analysis-ik/8.15.3
