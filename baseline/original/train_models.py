from src.data import ROOT,load_sales,to_wide
from src.experiments import evaluate_forecast
if __name__=='__main__':
    metrics,predictions,_,_,meta=evaluate_forecast(to_wide(load_sales()))
    (ROOT/'results').mkdir(exist_ok=True)
    metrics.to_csv(ROOT/'results/forecast_metrics.csv',index=False)
    predictions.to_csv(ROOT/'results/forecast_predictions.csv',index=False)
    print(meta['model_version'],meta['validation'])
    print('Run research.py to refresh policy results after any model change.')
