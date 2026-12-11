package in.transfer.localapp;

import android.app.Activity;
import android.app.DownloadManager;
import android.content.Intent;
import android.content.Context;
import android.graphics.Color;
import android.net.Uri;
import android.os.Bundle;
import android.os.Environment;
import android.view.View;
import android.view.ViewGroup;
import android.webkit.*;
import android.widget.*;
import java.net.URI;

public class MainActivity extends Activity {
    private WebView web;
    private EditText address;
    private ValueCallback<Uri[]> chooser;
    private String origin="";
    private static final int PICK=17;
    private int dp(int v){return Math.round(v*getResources().getDisplayMetrics().density);}
    private boolean local(String value){
        try {
            URI u=new URI(value);
            if(!"http".equals(u.getScheme()) || u.getUserInfo()!=null || u.getHost()==null) return false;
            String[] p=u.getHost().split("\\.");
            if(p.length!=4)return false;
            int[] n=new int[4];
            for(int i=0;i<4;i++){if(!p[i].matches("[0-9]{1,3}"))return false;n[i]=Integer.parseInt(p[i]);if(n[i]>255)return false;}
            return n[0]==10 || (n[0]==192&&n[1]==168) || (n[0]==172&&n[1]>=16&&n[1]<=31);
        } catch(Exception e){return false;}
    }
    private String base(String s){
        URI u=URI.create(s);
        return "http://"+u.getHost()+(u.getPort()==-1?"":":"+u.getPort());
    }
    private boolean allowed(String url){try{return local(url)&&base(url).equals(origin);}catch(Exception e){return false;}}
    private void toast(String s){Toast.makeText(this,s,Toast.LENGTH_LONG).show();}
    @Override public void onCreate(Bundle b){
        super.onCreate(b);
        LinearLayout root=new LinearLayout(this);root.setOrientation(LinearLayout.VERTICAL);root.setBackgroundColor(Color.rgb(241,245,249));
        LinearLayout top=new LinearLayout(this);top.setOrientation(LinearLayout.VERTICAL);top.setPadding(dp(16),dp(12),dp(16),dp(12));top.setBackgroundColor(Color.rgb(20,33,61));
        TextView title=new TextView(this);title.setText("Transfer 2.0");title.setTextColor(Color.WHITE);title.setTextSize(23);top.addView(title);
        TextView hint=new TextView(this);hint.setText("Local Wi-Fi • No internet required");hint.setTextColor(Color.rgb(191,219,254));top.addView(hint);
        address=new EditText(this);address.setSingleLine(true);address.setInputType(android.text.InputType.TYPE_CLASS_TEXT|android.text.InputType.TYPE_TEXT_VARIATION_URI);address.setTextColor(Color.WHITE);address.setHintTextColor(Color.LTGRAY);address.setHint("192.168.43.120:8000");address.setText(getPreferences(0).getString("address",""));top.addView(address);
        Button connect=new Button(this);connect.setText("Connect to laptop");top.addView(connect);root.addView(top);
        web=new WebView(this);root.addView(web,new LinearLayout.LayoutParams(-1,0,1));setContentView(root);
        WebSettings s=web.getSettings();s.setJavaScriptEnabled(true);s.setDomStorageEnabled(true);s.setAllowFileAccess(false);s.setAllowContentAccess(false);s.setMixedContentMode(WebSettings.MIXED_CONTENT_NEVER_ALLOW);
        CookieManager.getInstance().setAcceptCookie(true);
        web.setWebViewClient(new WebViewClient(){
            @Override public boolean shouldOverrideUrlLoading(WebView v,WebResourceRequest r){return !allowed(r.getUrl().toString());}
            @Override public WebResourceResponse shouldInterceptRequest(WebView v,WebResourceRequest r){
                if(!allowed(r.getUrl().toString()))return new WebResourceResponse("text/plain","UTF-8",new java.io.ByteArrayInputStream(new byte[0]));
                return null;
            }
            @Override public void onReceivedError(WebView v,WebResourceRequest r,WebResourceError e){if(r.isForMainFrame())toast("Connection failed. Check the IP, Wi-Fi and laptop server.");}
        });
        web.setWebChromeClient(new WebChromeClient(){
            @Override public boolean onShowFileChooser(WebView v,ValueCallback<Uri[]> cb,FileChooserParams p){
                if(!allowed(v.getUrl()))return false;
                if(chooser!=null)chooser.onReceiveValue(null);chooser=cb;
                Intent i=new Intent(Intent.ACTION_OPEN_DOCUMENT);i.addCategory(Intent.CATEGORY_OPENABLE);i.setType("*/*");i.putExtra(Intent.EXTRA_ALLOW_MULTIPLE,true);
                try{startActivityForResult(i,PICK);return true;}catch(Exception e){chooser.onReceiveValue(null);chooser=null;return false;}
            }
        });
        web.setDownloadListener((url,agent,disposition,mime,length)->{
            if(!allowed(url)){toast("Blocked non-local download");return;}
            try{
                String name=URLUtil.guessFileName(url,disposition,mime).replaceAll("[/\\\\]","_");
                DownloadManager.Request request=new DownloadManager.Request(Uri.parse(url));
                String cookie=CookieManager.getInstance().getCookie(url);
                if(cookie!=null)request.addRequestHeader("Cookie",cookie);
                request.setTitle(name);request.setNotificationVisibility(DownloadManager.Request.VISIBILITY_VISIBLE_NOTIFY_COMPLETED);
                request.setDestinationInExternalPublicDir(Environment.DIRECTORY_DOWNLOADS,name);
                ((DownloadManager)getSystemService(Context.DOWNLOAD_SERVICE)).enqueue(request);
                toast("Downloading to Downloads");
            }catch(Exception e){toast("Download could not start: "+e.getMessage());}
        });
        connect.setOnClickListener(v->{
            String url=address.getText().toString().trim();
            if(!url.contains("://"))url="http://"+url;
            if(!local(url)){toast("Enter the laptop's private Wi-Fi IPv4 address and port.");return;}
            origin=base(url);getPreferences(0).edit().putString("address",origin).apply();web.loadUrl(origin+"/");
        });
        web.loadDataWithBaseURL(null,"<html><body style='font:18px sans-serif;padding:24px;color:#14213d'><h2>Connect to your laptop</h2><p>Start Transfer.exe on Windows. Connect both devices to the same Wi-Fi or hotspot. Enter the local address above and tap Connect.</p><p>Use a trusted network. Your files do not go through a cloud server.</p></body></html>","text/html","UTF-8",null);
    }
    @Override protected void onActivityResult(int r,int result,Intent data){
        super.onActivityResult(r,result,data);
        if(r!=PICK||chooser==null)return;
        Uri[] selected=null;
        if(result==RESULT_OK&&data!=null){
            if(data.getClipData()!=null){selected=new Uri[data.getClipData().getItemCount()];for(int i=0;i<selected.length;i++)selected[i]=data.getClipData().getItemAt(i).getUri();}
            else if(data.getData()!=null)selected=new Uri[]{data.getData()};
        }
        chooser.onReceiveValue(selected);chooser=null;
    }
    @Override public void onBackPressed(){if(web.canGoBack())web.goBack();else super.onBackPressed();}
}
